import rclpy
import math
import time
import signal

from rclpy.node import Node
from rclpy.executors import ExternalShutdownException

from rclpy.qos import QoSProfile
from rclpy.qos import ReliabilityPolicy
from rclpy.qos import DurabilityPolicy

from nav_msgs.msg import OccupancyGrid
from sensor_msgs.msg import LaserScan
from rclpy.qos import qos_profile_sensor_data
from rcl_interfaces.msg import ParameterDescriptor
from rclpy.signals import SignalHandlerOptions
from rclpy.parameter import Parameter

from collections import deque

from rclpy.time import Time

from tf2_ros import Buffer
from tf2_ros import TransformListener
from tf2_ros import TransformException

from rclpy.action import ActionClient

from geometry_msgs.msg import PoseStamped, Point
from visualization_msgs.msg import Marker, MarkerArray
from std_msgs.msg import ColorRGBA

from nav2_msgs.action import ComputePathToPose
from nav2_msgs.action import NavigateToPose

from action_msgs.msg import GoalStatus


class FrontierExplorationNode(Node):

    def __init__(self):
        super().__init__('frontier_exploration_node')

        self.get_logger().info(
            'Frontier Exploration Node has started.'
        )

        # =============================================================
        # Map Subscriber
        # =============================================================

        # Store the latest occupancy grid map
        self.map_data = None

        # =============================================================
        # Occupancy Grid Processing
        # =============================================================

        # Occupancy grid values
        self.FREE = 0
        self.OCCUPIED = 100
        self.UNKNOWN = -1

        # Store the processed two-dimensional map
        self.grid = None

        # Map properties
        self.width = 0
        self.height = 0
        self.resolution = 0.0

        # =============================================================
        # Frontier Detection
        # =============================================================

        # Store detected frontier cells
        self.frontier_cells = []

        # Four-connected neighbouring cells
        self.neighbours_4 = [
            (1, 0),
            (-1, 0),
            (0, 1),
            (0, -1)
        ]

        # =============================================================
        # Frontier Clustering
        # =============================================================

        # Store groups of connected frontier cells
        self.frontier_clusters = []

        # Minimum number of cells in a frontier cluster
        self.min_cluster_size = self.config_parameter('min_cluster_size', 5)

        # Eight-connected neighbouring cells
        self.neighbours_8 = [
            (1, 0),
            (-1, 0),
            (0, 1),
            (0, -1),
            (1, 1),
            (1, -1),
            (-1, 1),
            (-1, -1)
        ]

        # =============================================================
        # Map and Costmap Subscriptions
        # =============================================================

        # QoS configuration for the map subscriber
        map_qos = QoSProfile(
            depth=1,
            reliability=ReliabilityPolicy.RELIABLE,
            durability=DurabilityPolicy.TRANSIENT_LOCAL
        )

        # Subscribe to the map published by SLAM Toolbox
        self.map_subscriber = self.create_subscription(
            OccupancyGrid,
            '/map',
            self.map_callback,
            map_qos
        )

        # Subscribe to the Nav2 global costmap
        self.costmap_subscriber = self.create_subscription(
            OccupancyGrid,
            '/global_costmap/costmap',
            self.costmap_callback,
            map_qos
        )

        # =============================================================
        # Robot Localisation
        # =============================================================

        # Coordinate frames
        self.map_frame = self.config_parameter('map_frame', 'map')
        self.robot_frame = self.config_parameter('robot_frame', 'base_footprint')

        # Robot position and orientation
        self.robot_x = None
        self.robot_y = None
        self.robot_yaw = None

        # TF buffer and listener
        self.tf_buffer = Buffer()

        self.tf_listener = TransformListener(
            self.tf_buffer,
            self
        )

        # =============================================================
        # Goal Selection
        # =============================================================

        # Frontier scoring parameters
        self.gain_weight = self.config_parameter('gain_weight', 1.0)
        self.distance_weight = self.config_parameter('distance_weight', 1.0)

        # Goal selection parameters (metres)
        self.goal_clearance = self.config_parameter('goal_clearance', 0.4)
        self.goal_search_radius = self.config_parameter('goal_search_radius', 1.0)
        self.min_goal_distance = self.config_parameter('min_goal_distance', 0.3)

        # Maximum acceptable global costmap value
        self.max_goal_cost = self.config_parameter('max_goal_cost', 50)

        # Store the latest global costmap
        self.costmap_data = None

        # Store candidate exploration goals
        self.candidate_goals = []

        # =============================================================
        # Reachability Checking
        # =============================================================

        # Nav2 path planning action client
        self.path_client = ActionClient(
            self,
            ComputePathToPose,
            '/compute_path_to_pose'
        )

        # Path planning state
        self.path_check_in_progress = False

        # Store the currently evaluated candidate
        self.path_check_candidate = None

        # Store the path planning goal handle
        self.path_goal_handle = None

        # Store the reachability result
        self.path_check_result = None

        # Maximum acceptable path endpoint error (metres)
        self.path_endpoint_tolerance = self.config_parameter('path_endpoint_tolerance', 0.1)

        # =============================================================
        # Navigation Action Client
        # =============================================================

        # Nav2 navigation action client
        self.navigation_client = ActionClient(
            self,
            NavigateToPose,
            '/navigate_to_pose'
        )

        # Navigation state
        self.navigation_in_progress = False

        # Store the current navigation destination
        self.navigation_candidate = None

        # Store the navigation goal handle
        self.navigation_goal_handle = None

        # Store the navigation result
        self.navigation_result = None

        # Store navigation feedback
        self.navigation_feedback = None

        # Store navigation start time
        self.navigation_start_time = None

        # Navigation cancellation state
        self.navigation_cancel_requested = False

        # =========================================================
        # Autonomous exploration state machine
        # =========================================================

        # Exploration state
        self.exploration_state = 'WAITING'

        # Exploration timing parameters (seconds)
        self.exploration_period = self.config_parameter('exploration_period', 0.5)
        self.map_settling_time = self.config_parameter('map_settling_time', 3.0)
        self.retry_interval = self.config_parameter('retry_interval', 5.0)

        # Store the current candidate index
        self.candidate_index = 0

        # Store the time when the current state started
        self.state_start_time = self.get_clock().now()

        # Exploration statistics
        self.successful_goals = 0
        self.failed_goals = 0
        self.unreachable_goals = 0
        self.total_planned_distance = 0.0

        # Enable exploration only after the remaining steps
        self.declare_parameter('exploration_enabled', False, ignore_override=True)

        # Autonomous exploration timer
        self.exploration_timer = self.create_timer(
            self.exploration_period,
            self.exploration_callback
        )

        # =========================================================
        # Failure handling and recovery
        # =========================================================

        # Action timeouts (seconds)
        self.path_timeout = self.config_parameter('path_timeout', 10.0)
        self.navigation_timeout = self.config_parameter('navigation_timeout', 300.0)
        self.progress_timeout = self.config_parameter('progress_timeout', 30.0)
        self.goal_approach_timeout = self.config_parameter('goal_approach_timeout', 60.0)
        self.feedback_timeout = self.config_parameter('feedback_timeout', 10.0)
        self.max_consecutive_failures = self.config_parameter('max_consecutive_failures', 5)
        self.consecutive_failures = 0
        self.min_angular_progress = self.config_parameter('min_angular_progress', 0.2)
        self.min_translation_progress = self.config_parameter('min_translation_progress', 0.1)
        self.cancellation_timeout = self.config_parameter('cancellation_timeout', 10.0)

        # Navigation progress requirements
        self.min_navigation_progress = self.config_parameter('min_navigation_progress', 0.1)
        self.max_recoveries = self.config_parameter('max_recoveries', 5)

        # Failed-goal management
        self.failed_goal_radius = self.config_parameter('failed_goal_radius', 0.5)
        self.failed_goal_cooldown = self.config_parameter('failed_goal_cooldown', 120.0)
        self.failed_goal_history = []

        # =============================================================
        # Successful Goal Memory
        # =============================================================

        self.successful_goal_radius = self.config_parameter('successful_goal_radius', 0.6)
        self.successful_goal_cooldown = self.config_parameter('successful_goal_cooldown', 180.0)
        self.successful_goal_history = []

        # =============================================================
        # Information Gain Monitoring
        # =============================================================

        self.min_information_gain = self.config_parameter('min_information_gain', 0.1)  # square metres
        self.gain_baseline = None
        self.gain_pending = False
        self.gain_result_map = None
        self.productive_goals = 0
        self.low_gain_goals = 0
        self.consecutive_low_gain_goals = 0
        self.max_consecutive_low_gain_goals = self.config_parameter('max_consecutive_low_gain_goals', 5)
        self.unmeasured_goals = 0
        self.total_observed_gain = 0.0

        # Data freshness requirements (seconds)
        self.max_costmap_age = self.config_parameter('max_costmap_age', 3.0)
        self.max_tf_age = self.config_parameter('max_tf_age', 1.0)
        self.max_tf_future = self.config_parameter('max_tf_future', 0.3)
        self.max_costmap_wall_age = self.config_parameter('max_costmap_wall_age', 3.0)
        self.freshness_grace_wall = self.config_parameter('freshness_grace_wall', 0.5)
        self.freshness_failure_since = None
        self.last_freshness_warning = -math.inf
        self.last_costmap_ros_time = None
        self.data_interruptions = 0
        self.max_data_interruptions = self.config_parameter('max_data_interruptions', 5)

        # =============================================================
        # Completion Detection
        # =============================================================

        # Exploration completion detection
        self.max_map_age = self.config_parameter('max_map_age', 5.0)  # Completion evidence only
        self.completion_observations = self.config_parameter('completion_observations', 5)
        self.completion_duration = self.config_parameter('completion_duration', 10.0)
        self.no_goal_timeout = self.config_parameter('no_goal_timeout', 240.0)
        self.frontier_free_count = 0
        self.frontier_free_since = None
        self.no_goal_since = None

        # =============================================================
        # Watchdog State
        # =============================================================


        # =============================================================
        # Physical sensor monitoring
        # =============================================================

        self.odom_frame = self.config_parameter('odom_frame', 'odom')
        self.laser_frame = self.config_parameter('laser_frame', 'laser')
        self.scan_topic = self.config_parameter('scan_topic', '/scan')
        self.max_active_map_age = self.config_parameter('max_active_map_age', 5.0)
        self.max_scan_age = self.config_parameter('max_scan_age', 0.5)
        self.max_odom_tf_age = self.config_parameter('max_odom_tf_age', 0.5)
        self.last_scan_wall = None
        self.last_scan_stamp = None
        self.scan_subscriber = self.create_subscription(
            LaserScan, self.scan_topic, self.scan_callback,
            qos_profile_sensor_data)

        # Latest map reception times
        self.last_map_time = None
        self.last_costmap_time = None

        # Path planning watchdog
        self.path_request_time = None
        self.path_cancel_requested = False
        self.path_cancel_time = None

        # Navigation watchdog
        self.navigation_request_time = None
        self.navigation_cancel_time = None

        # Navigation progress tracking
        self.last_progress_time = None
        self.best_remaining_distance = math.inf
        self.last_approach_time = None
        self.progress_pose = None
        self.last_feedback_wall = None

        # Cancellation and fault management
        self.abort_reason = None
        self.exploration_fault = None

        # Independent wall-clock watchdog timer
        from rclpy.clock import Clock, ClockType

        self.watchdog_clock = Clock(
            clock_type=ClockType.STEADY_TIME
        )

        self.watchdog_timer = self.create_timer(
            0.5,
            self.failure_watchdog_callback,
            clock=self.watchdog_clock
        )

        # =============================================================
        # RViz2 Visualisation
        # =============================================================

        self.marker_publisher = self.create_publisher(
            MarkerArray, '/leo/exploration_markers', 1
        )
        self.visualisation_timer = self.create_timer(
            1.0, self.publish_exploration_markers
        )

    # =============================================================
    # Map Subscriber
    # =============================================================

    # Receive and process the latest map
    def map_callback(self, msg):

        # Ensure the occupancy grid uses the expected frame
        if msg.header.frame_id != self.map_frame:

            self.get_logger().warning(
                f'Unexpected map frame: {msg.header.frame_id}'
            )

            return

        # Validate the received map dimensions and data
        if (
            msg.info.width == 0
            or msg.info.height == 0
            or msg.info.resolution <= 0.0
            or len(msg.data) != msg.info.width * msg.info.height
        ):
            self.get_logger().warning('Invalid occupancy grid received.')
            return

        first_map = self.map_data is None

        # Store the latest map
        self.map_data = msg

        self.last_map_time = time.monotonic()
        self.last_map_ros_time = self.get_clock().now()

        # Process the occupancy grid
        self.process_map()

        # Detect frontier cells
        self.detect_frontiers()

        # Group frontier cells into clusters
        self.cluster_frontiers()
        # Count distinct map receptions, not repeated timer ticks.
        if self.frontier_clusters:
            self.frontier_free_count = 0
            self.frontier_free_since = None
        elif (self.exploration_state in ('SELECTING', 'NO_CANDIDATES')
              and self.get_parameter('exploration_enabled').value):
            if self.frontier_free_since is None:
                self.frontier_free_since = self.get_clock().now()
            self.frontier_free_count += 1

        # Display information when the first map is received
        if first_map:

            cluster_sizes = [
                len(cluster)
                for cluster in self.frontier_clusters
            ]

            self.get_logger().info(
                f'Map received successfully.\n'
                f'Frame: {msg.header.frame_id}\n'
                f'Width: {self.width} cells\n'
                f'Height: {self.height} cells\n'
                f'Resolution: {self.resolution:.3f} m/cell\n'
                f'Total cells: {len(msg.data)}\n'
                f'Frontier cells: {len(self.frontier_cells)}\n'
                f'Frontier clusters: {len(self.frontier_clusters)}\n'
                f'Cluster sizes: {cluster_sizes}'
            )

    # =============================================================
    # Global Costmap Subscriber
    # =============================================================

    # Receive and store the latest global costmap
    def costmap_callback(self, msg):

        # Validate the coordinate frame
        if msg.header.frame_id != self.map_frame:
            return

        # Validate the costmap dimensions
        if (
            msg.info.width == 0
            or msg.info.height == 0
            or msg.info.resolution <= 0.0
            or len(msg.data) != msg.info.width * msg.info.height
        ):
            self.get_logger().warning(
                'Invalid global costmap received.'
            )

            return

        first_costmap = self.costmap_data is None

        # Store the latest costmap
        self.costmap_data = msg

        self.last_costmap_time = time.monotonic()
        self.last_costmap_ros_time = self.get_clock().now()

        if first_costmap:

            self.get_logger().info(
                'Global costmap received successfully.'
            )

    # =============================================================
    # Frontier Detection
    # =============================================================

    # Detect all frontier cells
    def detect_frontiers(self):
        self.frontier_cells = [
            (x, y) for y in range(self.height)
            for x in range(self.width) if self.is_frontier(x, y)
        ]

    # =============================================================
    # Frontier Clustering
    # =============================================================

    # Group connected frontier cells using Breadth-First Search
    def cluster_frontiers(self):

        # Remove previously generated clusters
        self.frontier_clusters = []

        # Store frontier cells that have not been processed
        unvisited = set(self.frontier_cells)

        # Continue until all frontier cells have been processed
        while unvisited:

            # Select an unvisited frontier cell
            start_cell = unvisited.pop()

            # Initialise a new frontier cluster
            cluster = [start_cell]

            # Initialise the BFS queue
            queue = deque([start_cell])

            # Search for connected frontier cells
            while queue:

                x, y = queue.popleft()

                # Examine all eight neighbouring cells
                for dx, dy in self.neighbours_8:

                    neighbour = (x + dx, y + dy)

                    # Check whether the neighbour is an unvisited frontier
                    if neighbour in unvisited:

                        # Mark the neighbour as visited
                        unvisited.remove(neighbour)

                        # Add the neighbour to the current cluster
                        cluster.append(neighbour)

                        # Add the neighbour to the BFS queue
                        queue.append(neighbour)

            # Retain sufficiently large frontier clusters
            if len(cluster) >= self.min_cluster_size:

                self.frontier_clusters.append(cluster)

        # Sort clusters from largest to smallest
        self.frontier_clusters.sort(
            key=len,
            reverse=True
        )

    # =============================================================
    # Robot Localisation and Coordinate Transforms
    # =============================================================

    # Convert quaternion orientation into yaw
    def quaternion_to_yaw(self, quaternion):

        qx = quaternion.x
        qy = quaternion.y
        qz = quaternion.z
        qw = quaternion.w

        sin_yaw = 2.0 * (qw * qz + qx * qy)

        cos_yaw = 1.0 - 2.0 * (qy**2 + qz**2)

        yaw = math.atan2(sin_yaw, cos_yaw)

        return yaw

    # Obtain the robot's current pose in the map frame
    def update_robot_pose(self):

        try:

            transform = self.tf_buffer.lookup_transform(
                self.map_frame,
                self.robot_frame,
                Time()
            )

        except TransformException:

            # Robot localisation is currently unavailable
            self.robot_x = None
            self.robot_y = None
            self.robot_yaw = None

            return False

        # Extract robot position
        self.robot_x = transform.transform.translation.x
        self.robot_y = transform.transform.translation.y

        # Extract robot orientation
        self.robot_yaw = self.quaternion_to_yaw(
            transform.transform.rotation
        )

        return True

    # Convert occupancy grid coordinates into map coordinates
    def grid_to_world(self, grid_x, grid_y):

        # Obtain the map origin
        origin = self.map_data.info.origin

        origin_x = origin.position.x
        origin_y = origin.position.y

        origin_yaw = self.quaternion_to_yaw(
            origin.orientation
        )

        # Calculate the centre of the grid cell
        local_x = (grid_x + 0.5) * self.resolution
        local_y = (grid_y + 0.5) * self.resolution

        # Rotate and translate into the map frame
        world_x = (
            origin_x
            + local_x * math.cos(origin_yaw)
            - local_y * math.sin(origin_yaw)
        )

        world_y = (
            origin_y
            + local_x * math.sin(origin_yaw)
            + local_y * math.cos(origin_yaw)
        )

        return world_x, world_y

    # Convert map coordinates into occupancy grid coordinates
    def world_to_grid(self, world_x, world_y):

        # Obtain the map origin
        origin = self.map_data.info.origin

        origin_x = origin.position.x
        origin_y = origin.position.y

        origin_yaw = self.quaternion_to_yaw(
            origin.orientation
        )

        # Remove the map origin translation
        dx = world_x - origin_x
        dy = world_y - origin_y

        # Apply the inverse rotation
        local_x = (
            dx * math.cos(origin_yaw)
            + dy * math.sin(origin_yaw)
        )

        local_y = (
            -dx * math.sin(origin_yaw)
            + dy * math.cos(origin_yaw)
        )

        # Convert metres into grid indices
        grid_x = math.floor(local_x / self.resolution)
        grid_y = math.floor(local_y / self.resolution)

        return grid_x, grid_y

    # =============================================================
    # Goal Selection
    # =============================================================

    # Calculate the distance between the robot and a map position
    def distance_to_robot(self, world_x, world_y):

        # Check whether robot localisation is available
        if self.robot_x is None or self.robot_y is None:
            return math.inf

        dx = world_x - self.robot_x
        dy = world_y - self.robot_y

        distance = math.hypot(dx, dy)

        return distance

    # Obtain the global costmap value at a world position
    def get_costmap_value(self, world_x, world_y):

        if self.costmap_data is None:
            return None

        info = self.costmap_data.info
        origin = info.origin

        origin_yaw = self.quaternion_to_yaw(
            origin.orientation
        )

        # Remove the costmap origin translation
        dx = world_x - origin.position.x
        dy = world_y - origin.position.y

        # Apply the inverse rotation
        local_x = (
            dx * math.cos(origin_yaw)
            + dy * math.sin(origin_yaw)
        )

        local_y = (
            -dx * math.sin(origin_yaw)
            + dy * math.cos(origin_yaw)
        )

        # Convert world coordinates into costmap indices
        grid_x = math.floor(local_x / info.resolution)
        grid_y = math.floor(local_y / info.resolution)

        # Check the costmap boundaries
        if not (
            0 <= grid_x < info.width
            and
            0 <= grid_y < info.height
        ):
            return None

        # Convert two-dimensional indices into a single index
        index = grid_y * info.width + grid_x

        return self.costmap_data.data[index]

    # Check whether a candidate goal has sufficient clearance
    def has_goal_clearance(self, grid_x, grid_y):

        # The candidate cell must be known free space
        if not self.is_free(grid_x, grid_y):
            return False

        # Convert the clearance distance into cells
        radius_cells = math.ceil(
            self.goal_clearance / self.resolution
        ) + 1

        # Half the diagonal length of a grid cell
        cell_margin = self.resolution / math.sqrt(2.0)

        # Examine surrounding cells
        for dy in range(-radius_cells, radius_cells + 1):

            for dx in range(-radius_cells, radius_cells + 1):

                distance = math.hypot(
                    dx,
                    dy
                ) * self.resolution

                # Ignore cells outside the clearance region
                if distance > self.goal_clearance + cell_margin:
                    continue

                neighbour_x = grid_x + dx
                neighbour_y = grid_y + dy

                # Reject occupied, unknown or invalid cells
                if not self.is_free(neighbour_x, neighbour_y):
                    return False

        return True

    # Find a representative cell near the cluster centre
    def get_cluster_centre(self, cluster):

        # Calculate the mean grid coordinates
        centre_x = sum(
            cell[0] for cell in cluster
        ) / len(cluster)

        centre_y = sum(
            cell[1] for cell in cluster
        ) / len(cluster)

        # Find the actual frontier cell closest to the mean
        centre_cell = min(
            cluster,
            key=lambda cell: (
                (cell[0] - centre_x)**2
                + (cell[1] - centre_y)**2
            )
        )

        return centre_cell

    # Find a suitable navigation goal near a frontier cluster
    def find_cluster_goal(self, cluster):

        centre_x, centre_y = self.get_cluster_centre(
            cluster
        )

        search_cells = math.ceil(
            self.goal_search_radius / self.resolution
        )

        best_goal = None
        best_score = -math.inf

        # Estimate the exploration benefit
        gain = len(cluster) * self.resolution

        # Remove expired successful destinations once per cluster search
        self.remove_expired_successful_goals()

        # Search surrounding grid cells
        for dy in range(-search_cells, search_cells + 1):

            for dx in range(-search_cells, search_cells + 1):

                frontier_distance = (
                    math.hypot(dx, dy) * self.resolution
                )

                if frontier_distance > self.goal_search_radius:
                    continue

                grid_x = centre_x + dx
                grid_y = centre_y + dy

                # Check whether the cell is free
                if not self.is_free(grid_x, grid_y):
                    continue

                # Convert grid coordinates into world coordinates
                world_x, world_y = self.grid_to_world(
                    grid_x,
                    grid_y
                )

                # Calculate the distance from the robot
                robot_distance = self.distance_to_robot(
                    world_x,
                    world_y
                )

                # Exclude recently failed destinations
                if self.is_failed_goal(world_x, world_y):
                    continue

                # Avoid recently visited destinations
                if self.is_recent_successful_goal(world_x, world_y):
                    continue

                # Reject goals too close to the robot
                if robot_distance < self.min_goal_distance:
                    continue

                # Check the global costmap
                cost = self.get_costmap_value(
                    world_x,
                    world_y
                )

                if cost is None:
                    continue

                if cost < 0 or cost > self.max_goal_cost:
                    continue

                # Calculate the exploration score
                score = (
                    self.gain_weight * gain
                    - self.distance_weight * robot_distance
                    - frontier_distance
                )

                # Ignore candidates worse than the current best
                if score <= best_score:
                    continue

                # Check the surrounding map clearance
                if not self.has_goal_clearance(grid_x, grid_y):
                    continue

                # Store the best candidate
                best_score = score

                best_goal = {
                    'x': world_x,
                    'y': world_y,
                    'score': score,
                    'distance': robot_distance,
                    'cluster_size': len(cluster),
                    'cost': cost
                }

        return best_goal

    # Generate and rank candidate exploration goals
    def select_candidate_goals(self):

        # Remove previously generated candidates
        self.candidate_goals = []

        # Ensure the SLAM map is available
        if self.map_data is None:
            return []

        # Ensure the global costmap is available
        if self.costmap_data is None:
            return []

        # Obtain the latest robot pose
        if not self.update_robot_pose():
            return []

        # Evaluate every frontier cluster
        for cluster in self.frontier_clusters:

            goal = self.find_cluster_goal(cluster)

            if goal is not None:

                self.candidate_goals.append(goal)

        # Sort candidate goals by exploration score
        self.candidate_goals.sort(
            key=lambda goal: goal['score'],
            reverse=True
        )

        return self.candidate_goals

    # Convert a candidate goal into a PoseStamped message
    def create_goal_pose(self, candidate):

        goal_pose = PoseStamped()

        # Set the coordinate frame and timestamp
        goal_pose.header.frame_id = self.map_frame
        goal_pose.header.stamp = (
            self.get_clock().now().to_msg()
        )

        # Set the destination position
        goal_pose.pose.position.x = float(candidate['x'])
        goal_pose.pose.position.y = float(candidate['y'])
        goal_pose.pose.position.z = 0.0

        # Calculate the desired heading
        dx = candidate['x'] - self.robot_x
        dy = candidate['y'] - self.robot_y

        yaw = math.atan2(dy, dx)

        # Convert yaw into quaternion orientation
        goal_pose.pose.orientation.x = 0.0
        goal_pose.pose.orientation.y = 0.0

        goal_pose.pose.orientation.z = math.sin(
            yaw / 2.0
        )

        goal_pose.pose.orientation.w = math.cos(
            yaw / 2.0
        )

        return goal_pose

    # =============================================================
    # Reachability Checking
    # =============================================================

    # Request a navigation path from Nav2
    def request_path_check(self, candidate):

        if self.exploration_fault is not None:
            return False
        if not self.get_parameter('exploration_enabled').value:
            return False
        if not self.exploration_data_is_fresh():
            return False

        if self.navigation_in_progress:
            return False

        # Prevent multiple simultaneous path requests
        if self.path_check_in_progress:
            return False

        # Check whether the planner action server is available
        if not self.path_client.server_is_ready():
            return False

        # Ensure robot localisation is available
        if not self.update_robot_pose():
            return False

        # Create the path planning request
        goal = ComputePathToPose.Goal()

        # Set the destination
        goal.goal = self.create_goal_pose(candidate)

        # Use the robot's current position as the starting pose
        goal.use_start = False

        # Select our configured Nav2 planner
        goal.planner_id = 'GridBased'

        # Update the path planning state
        self.path_check_in_progress = True
        self.path_check_candidate = candidate.copy()
        self.path_check_result = None
        self.path_goal_handle = None

        self.initialise_path_watchdog()

        # Send the request asynchronously
        try:
            future = self.path_client.send_goal_async(goal)
        except Exception as error:
            self.enter_fault_state(f'Action dispatch failed: {error}')
            return False

        # Register the goal response callback
        future.add_done_callback(
            self.path_goal_response_callback
        )

        return True

    # Handle the planner's response to the action request
    def path_goal_response_callback(self, future):

        try:

            goal_handle = future.result()

        except Exception as error:
            self.enter_fault_state(f'Unresolved action response: {error}')

            return

        # Check whether the planner accepted the request
        if not goal_handle.accepted:

            self.finish_path_check(
                reachable=False,
                reason='Path planning request rejected.'
            )

            return

        # Store the accepted goal handle
        self.path_goal_handle = goal_handle

        # Request the path planning result
        try:
            result_future = goal_handle.get_result_async()
            result_future.add_done_callback(self.path_result_callback)
        except Exception as error:
            self.enter_fault_state(f'Unable to request action result: {error}')

    # Calculate the total length of a navigation path
    def calculate_path_length(self, path):

        total_length = 0.0

        # Examine consecutive poses along the path
        for i in range(1, len(path.poses)):

            previous_pose = path.poses[i - 1].pose
            current_pose = path.poses[i].pose

            dx = (
                current_pose.position.x
                - previous_pose.position.x
            )

            dy = (
                current_pose.position.y
                - previous_pose.position.y
            )

            total_length += math.hypot(dx, dy)

        return total_length

    # Check whether the calculated path reaches the requested goal
    def validate_path_endpoint(self, path, candidate):

        # Reject empty paths
        if len(path.poses) == 0:
            return False

        # Ensure the path uses the expected coordinate frame
        if path.header.frame_id != self.map_frame:
            return False

        # Obtain the final pose of the calculated path
        final_pose = path.poses[-1].pose

        # Calculate the endpoint error
        dx = final_pose.position.x - candidate['x']
        dy = final_pose.position.y - candidate['y']

        endpoint_error = math.hypot(dx, dy)

        return endpoint_error <= self.path_endpoint_tolerance

    # Process the final path planning result
    def path_result_callback(self, future):

        try:

            response = future.result()

        except Exception as error:
            self.enter_fault_state(f'Unresolved action response: {error}')

            return

        # Check the action status
        if response.status != GoalStatus.STATUS_SUCCEEDED:

            self.finish_path_check(
                reachable=False,
                reason=(
                    f'Path planning failed. '
                    f'Action status: {response.status}'
                )
            )

            return

        # Check the Nav2 error code
        if response.result.error_code != 0:

            self.finish_path_check(
                reachable=False,
                reason=(
                    f'Planner error: '
                    f'{response.result.error_code}'
                )
            )

            return

        # Obtain the calculated navigation path
        path = response.result.path

        # Check whether the path reaches the requested goal
        if not self.validate_path_endpoint(
            path,
            self.path_check_candidate
        ):

            self.finish_path_check(
                reachable=False,
                reason='Invalid path endpoint.'
            )

            return

        # Calculate the navigation path length
        path_length = self.calculate_path_length(path)

        # Store the successful reachability result
        self.finish_path_check(
            reachable=True,
            reason='Valid navigation path found.',
            path=path,
            path_length=path_length
        )

    # Store the result and reset the path planning state
    def finish_path_check(
        self,
        reachable,
        reason,
        path=None,
        path_length=None
    ):

        if self.path_cancel_time is not None:
            reachable = False
            reason = 'Path planning cancellation requested.'
            path = None
            path_length = None
        self.path_request_time = None
        self.path_cancel_requested = False
        self.path_cancel_time = None

        # Store the completed reachability check
        self.path_check_result = {
            'candidate': self.path_check_candidate,
            'reachable': reachable,
            'reason': reason,
            'path': path,
            'path_length': path_length
        }

        # Reset the active path planning state
        self.path_check_in_progress = False
        self.path_check_candidate = None
        self.path_goal_handle = None

        # Display the result
        if reachable:

            self.get_logger().info(
                f'Candidate is reachable.\n'
                f'Path length: {path_length:.3f} m'
            )

        else:

            self.get_logger().warning(
                f'Candidate reachability check failed: '
                f'{reason}'
            )

    # =============================================================
    # Navigation Action Client
    # =============================================================

    # Revalidate a candidate before sending a navigation goal
    def revalidate_candidate(self, candidate):

        if not self.exploration_data_is_fresh():
            return False
        if self.is_failed_goal(candidate['x'], candidate['y']):
            return False
        self.remove_expired_successful_goals()
        if self.is_recent_successful_goal(candidate['x'], candidate['y']):
            return False

        # Ensure the required maps are available
        if self.map_data is None:
            return False

        if self.costmap_data is None:
            return False

        # Convert the destination into current map coordinates
        grid_x, grid_y = self.world_to_grid(
            candidate['x'],
            candidate['y']
        )

        # Check whether the destination is still free
        if not self.is_free(grid_x, grid_y):
            return False

        # Check whether sufficient clearance remains
        if not self.has_goal_clearance(grid_x, grid_y):
            return False

        # Obtain the latest global costmap value
        cost = self.get_costmap_value(
            candidate['x'],
            candidate['y']
        )

        # Reject unavailable or unsuitable costmap cells
        if cost is None:
            return False

        if cost < 0 or cost > self.max_goal_cost:
            return False

        return True

    # Send a reachable exploration goal to Nav2
    def request_navigation(self, candidate):

        if self.exploration_fault is not None:
            return False
        if not self.get_parameter('exploration_enabled').value:
            return False
        if not self.exploration_data_is_fresh():
            return False

        # Prevent simultaneous navigation goals
        if self.navigation_in_progress:
            return False

        # Prevent navigation during a path planning request
        if self.path_check_in_progress:
            return False

        # Ensure a completed reachability check is available
        if self.path_check_result is None:
            return False

        # Ensure the candidate is reachable
        if not self.path_check_result['reachable']:
            return False

        # Ensure the reachability result belongs to this candidate
        if self.path_check_result['candidate'] != candidate:
            return False

        # Check whether the navigation server is available
        if not self.navigation_client.server_is_ready():
            return False

        # Obtain the latest robot pose
        if not self.update_robot_pose():
            return False

        # Revalidate the destination
        if not self.revalidate_candidate(candidate):
            return False

        # Create the navigation action goal
        goal = NavigateToPose.Goal()

        # Set the destination pose
        goal.pose = self.create_goal_pose(candidate)

        # Use Nav2's default behaviour tree
        goal.behavior_tree = ''

        # Update the navigation state
        self.navigation_in_progress = True
        self.navigation_candidate = candidate.copy()
        self.navigation_goal_handle = None
        self.navigation_result = None
        self.navigation_feedback = None
        self.navigation_cancel_requested = False

        # Record the navigation start time
        self.navigation_start_time = (
            self.get_clock().now()
        )

        # Retain the pre-navigation occupancy grid for comparison.
        self.gain_baseline = self.map_data
        self.gain_pending = False
        self.gain_result_map = None
        self.initialise_navigation_watchdog()

        # Send the navigation goal asynchronously
        try:
            future = self.navigation_client.send_goal_async(
                goal,
                feedback_callback=self.navigation_feedback_callback
            )
        except Exception as error:
            self.enter_fault_state(f'Action dispatch failed: {error}')
            return False

        # Register the goal response callback
        future.add_done_callback(
            self.navigation_goal_response_callback
        )

        self.get_logger().info(
            f'Navigation goal requested.\n'
            f'Goal x: {candidate["x"]:.3f} m\n'
            f'Goal y: {candidate["y"]:.3f} m\n'
            f'Exploration score: {candidate["score"]:.3f}'
        )

        return True

    # Handle the navigation server's response
    def navigation_goal_response_callback(self, future):

        try:

            goal_handle = future.result()

        except Exception as error:
            self.enter_fault_state(f'Unresolved action response: {error}')

            return

        # Check whether Nav2 accepted the navigation goal
        if not goal_handle.accepted:

            self.finish_navigation(
                succeeded=False,
                reason='Navigation goal rejected.'
            )

            return

        # Store the accepted goal handle
        self.navigation_goal_handle = goal_handle

        self.get_logger().info(
            'Navigation goal accepted.'
        )

        # Request the final navigation result
        try:
            result_future = goal_handle.get_result_async()
            result_future.add_done_callback(self.navigation_result_callback)
        except Exception as error:
            self.enter_fault_state(f'Unable to request action result: {error}')

    # Receive navigation progress information
    def navigation_feedback_callback(self, feedback_msg):

        if not self.navigation_in_progress:
            return
        self.last_feedback_wall = time.monotonic()
        feedback = feedback_msg.feedback

        # Store the latest navigation feedback
        self.navigation_feedback = {
            'current_pose': feedback.current_pose,

            'distance_remaining': float(
                feedback.distance_remaining
            ),

            'navigation_time': (
                feedback.navigation_time.sec
                + feedback.navigation_time.nanosec / 1e9
            ),

            'estimated_time_remaining': (
                feedback.estimated_time_remaining.sec
                + feedback.estimated_time_remaining.nanosec / 1e9
            ),

            'number_of_recoveries': (
                feedback.number_of_recoveries
            )
        }

    # Process the final navigation result
    def navigation_result_callback(self, future):

        try:

            response = future.result()

        except Exception as error:
            self.enter_fault_state(f'Unresolved action response: {error}')

            return

        # Check whether navigation was cancelled
        if response.status == GoalStatus.STATUS_CANCELED:

            self.finish_navigation(
                succeeded=False,
                reason='Navigation cancelled.'
            )

            return

        # Check whether navigation succeeded
        if response.status != GoalStatus.STATUS_SUCCEEDED:

            self.finish_navigation(
                succeeded=False,
                reason=(
                    f'Navigation failed. '
                    f'Action status: {response.status}'
                )
            )

            return

        # Check the Nav2 error code
        if response.result.error_code != 0:

            self.finish_navigation(
                succeeded=False,
                reason=(
                    f'Navigation error: '
                    f'{response.result.error_code}'
                )
            )

            return

        # Navigation completed successfully
        self.finish_navigation(
            succeeded=True,
            reason='Exploration goal reached successfully.'
        )

    # Store the navigation outcome and reset the state
    def finish_navigation(self, succeeded, reason):

        # Calculate the total navigation duration
        duration = None

        if self.navigation_start_time is not None:

            elapsed_time = (
                self.get_clock().now()
                - self.navigation_start_time
            )

            duration = elapsed_time.nanoseconds / 1e9

        if self.abort_reason is not None:
            succeeded = False
            reason = self.abort_reason
        self.navigation_request_time = None
        self.navigation_cancel_time = None
        self.last_progress_time = None
        self.best_remaining_distance = math.inf
        self.abort_reason = None

        # Remember only confirmed successful exploration destinations
        if succeeded:
            self.record_successful_goal(self.navigation_candidate)

        # Store the completed navigation result
        self.navigation_result = {
            'candidate': self.navigation_candidate,
            'succeeded': succeeded,
            'reason': reason,
            'duration': duration,
            'feedback': self.navigation_feedback
        }

        # Reset the navigation state
        self.navigation_in_progress = False
        self.navigation_candidate = None
        self.navigation_goal_handle = None
        self.navigation_start_time = None
        self.navigation_feedback = None
        self.navigation_cancel_requested = False

        # Invalidate the previous reachability result
        self.path_check_result = None

        # Display the navigation outcome
        if succeeded:

            self.get_logger().info(reason)

        else:

            self.get_logger().warning(reason)

        # Display the navigation duration
        if duration is not None:

            self.get_logger().info(
                f'Navigation duration: {duration:.2f} s'
            )

    # Request cancellation of the active navigation goal
    def cancel_navigation(self):

        # Ensure navigation is currently active
        if not self.navigation_in_progress:
            return False

        # Ensure the goal has been accepted
        if self.navigation_goal_handle is None:
            return False

        # Prevent repeated cancellation requests
        if self.navigation_cancel_requested:
            return False

        self.navigation_cancel_requested = True

        # Request cancellation asynchronously
        try:
            future = self.navigation_goal_handle.cancel_goal_async()
        except Exception as error:
            self.enter_fault_state(f'Navigation cancellation failed: {error}')
            return False

        # Register the cancellation response callback
        future.add_done_callback(
            lambda future, handle=self.navigation_goal_handle: (
                    self.navigation_cancel_response_callback(future)
                    if self.navigation_goal_handle is handle else None)
        )

        self.get_logger().warning(
            'Navigation cancellation requested.'
        )

        return True

    # Handle the navigation cancellation response
    def navigation_cancel_response_callback(self, future):

        try:

            response = future.result()

        except Exception as error:

            self.navigation_cancel_requested = False

            self.get_logger().warning(
                f'Cancellation request failed: {error}'
            )

            return

        # Check whether Nav2 accepted the cancellation
        if len(response.goals_canceling) > 0:

            self.get_logger().info(
                'Navigation cancellation accepted.'
            )

        else:

            self.navigation_cancel_requested = False

            self.get_logger().warning(
                'Navigation cancellation was not accepted.'
            )

    # =============================================================
    # Autonomous exploration state machine
    # =============================================================

    # Change the current exploration state
    def change_state(self, new_state):

        if self.exploration_state == new_state:
            return

        if new_state in ('WAITING', 'NAVIGATING', 'FAULT'):
            self.reset_completion_tracking()

        previous_state = self.exploration_state

        self.exploration_state = new_state
        self.state_start_time = self.get_clock().now()

        self.get_logger().info(
            f'Exploration state: '
            f'{previous_state} -> {new_state}'
        )


    # Calculate the time spent in the current state
    def get_state_duration(self):

        elapsed_time = (
            self.get_clock().now()
            - self.state_start_time
        )

        return elapsed_time.nanoseconds / 1e9


    # Check whether the required exploration systems are available
    def exploration_ready(self):

        if self.exploration_fault is not None or not self.exploration_data_is_fresh():
            return False

        # Check the SLAM map
        if self.map_data is None:
            return False

        # Check the global costmap
        if self.costmap_data is None:
            return False

        # Check robot localisation
        if not self.update_robot_pose():
            return False

        # Check the Nav2 planner
        if not self.path_client.server_is_ready():
            return False

        # Check the Nav2 navigation server
        if not self.navigation_client.server_is_ready():
            return False

        return True


    # Generate and rank exploration candidates
    def prepare_exploration_candidates(self):

        self.candidate_goals = (
            self.select_candidate_goals()
        )

        self.candidate_index = 0

        self.get_logger().info(
            f'Frontier cells: {len(self.frontier_cells)}\n'
            f'Frontier clusters: {len(self.frontier_clusters)}\n'
            f'Candidate goals: {len(self.candidate_goals)}'
        )

        return len(self.candidate_goals) > 0


    # Request a path for the next suitable candidate
    def check_next_candidate(self):

        if not self.exploration_data_is_fresh():
            return

        while self.candidate_index < len(
            self.candidate_goals
        ):

            candidate = self.candidate_goals[
                self.candidate_index
            ]

            # Ensure the candidate remains suitable
            if not self.revalidate_candidate(candidate):

                self.candidate_index += 1
                continue

            # Request path planning
            if self.request_path_check(candidate):

                self.get_logger().info(
                    f'Checking candidate '
                    f'{self.candidate_index + 1}/'
                    f'{len(self.candidate_goals)}\n'
                    f'Position: '
                    f'({candidate["x"]:.3f}, '
                    f'{candidate["y"]:.3f}) m\n'
                    f'Score: {candidate["score"]:.3f}'
                )

                self.change_state('CHECKING_PATH')

                return

            # Temporarily unable to request a path
            # Retry without discarding the candidate
            return

        # All candidates have been evaluated
        self.change_state('NO_CANDIDATES')


    # Process the completed path planning result
    def process_path_check_result(self):

        # Wait until path planning finishes
        if self.path_check_in_progress:
            return

        if self.path_check_result is None:
            return

        result = self.path_check_result

        candidate = result['candidate']

        # Candidate is unreachable
        if not result['reachable']:

            self.record_failed_goal(candidate, result['reason'])
            self.unreachable_goals += 1

            self.path_check_result = None

            self.candidate_index += 1

            self.check_next_candidate()

            return

        # Wait for fresh data before dispatching a navigation goal.
        if not self.exploration_data_is_fresh():
            return

        # Store the planned path length
        path_length = result['path_length']

        # Attempt to navigate towards the candidate
        if self.request_navigation(candidate):

            if path_length is not None:

                self.total_planned_distance += path_length

            self.change_state('NAVIGATING')

            return

        # Candidate is no longer suitable
        self.get_logger().warning(
            'Unable to start navigation for this candidate.'
        )

        self.path_check_result = None

        self.candidate_index += 1

        self.check_next_candidate()


    # Process the completed navigation result
    def process_navigation_result(self):

        # Wait until navigation finishes
        if self.navigation_in_progress:
            return

        if self.navigation_result is None:
            return

        result = self.navigation_result

        # Update exploration statistics
        if result['succeeded']:

            self.gain_pending = True
            self.gain_result_map = self.map_data
            self.successful_goals += 1
            self.consecutive_failures = 0
            self.data_interruptions = 0

        elif result['reason'].startswith('Data interruption:'):
            self.data_interruptions += 1

        elif result['reason'] != 'Autonomous exploration disabled.':

            self.failed_goals += 1
            self.consecutive_failures += 1
            self.record_failed_goal(result['candidate'], result['reason'])

        if not result['succeeded']:
            self.consecutive_low_gain_goals = 0
            self.gain_baseline = None

        # Display exploration statistics
        self.display_exploration_statistics()

        # Clear completed navigation result
        self.navigation_result = None

        if self.data_interruptions >= self.max_data_interruptions:
            self.finish_exploration('INCOMPLETE',
                'Repeated navigation data interruptions.')
            return

        if self.consecutive_failures >= self.max_consecutive_failures:
            self.finish_exploration('INCOMPLETE',
                'Maximum consecutive navigation failures reached.')
            return

        # Allow SLAM Toolbox and costmaps to update
        self.change_state('SETTLING')


    # =============================================================
    # Information Gain Monitoring
    # =============================================================

    def calculate_information_gain(self, before, after):
        # Compare cell centres in the shared map coordinate frame.
        if before is None or after is None:
            return None
        if before.header.frame_id != after.header.frame_id:
            return None
        a, b = before.info, after.info
        if not math.isclose(a.resolution, b.resolution, rel_tol=1e-6):
            return None
        ay = self.quaternion_to_yaw(a.origin.orientation)
        by = self.quaternion_to_yaw(b.origin.orientation)
        ca, sa = math.cos(ay), math.sin(ay)
        cb, sb = math.cos(by), math.sin(by)
        dx = b.origin.position.x - a.origin.position.x
        dy = b.origin.position.y - a.origin.position.y
        count = 0
        for index, value in enumerate(after.data):
            if value < 0:
                continue
            x = (index % b.width + 0.5) * b.resolution
            y = (index // b.width + 0.5) * b.resolution
            wx = dx + cb * x - sb * y
            wy = dy + sb * x + cb * y
            gx = math.floor((ca * wx + sa * wy) / a.resolution)
            gy = math.floor((-sa * wx + ca * wy) / a.resolution)
            if not (0 <= gx < a.width and 0 <= gy < a.height):
                count += 1
            elif before.data[gy * a.width + gx] == self.UNKNOWN:
                count += 1
        return count * b.resolution ** 2

    def finish_information_gain(self, latest):
        gain = self.calculate_information_gain(self.gain_baseline, latest)
        self.gain_pending = False
        self.gain_baseline = None
        self.gain_result_map = None
        if gain is None:
            self.unmeasured_goals += 1
            self.consecutive_low_gain_goals = 0
            self.get_logger().warning('Information gain unavailable.')
        else:
            self.total_observed_gain += gain
            if gain >= self.min_information_gain - 1e-9:
                self.productive_goals += 1
                self.consecutive_low_gain_goals = 0
                label = 'PRODUCTIVE'
            else:
                self.low_gain_goals += 1
                self.consecutive_low_gain_goals += 1
                label = 'LOW_GAIN'
            self.get_logger().info(
                f'Information gain: {gain:.3f} m² ({label})')
        self.display_exploration_statistics()

    # Display current exploration statistics
    def display_exploration_statistics(self):

        total_goals = (
            self.successful_goals
            + self.failed_goals
        )

        success_rate = 0.0

        if total_goals > 0:

            success_rate = (
                self.successful_goals
                / total_goals
                * 100.0
            )

        self.get_logger().info(
            f'\n'
            f'========== Exploration Statistics ==========\n'
            f'Successful goals: {self.successful_goals}\n'
            f'Productive goals: {self.productive_goals}\n'
            f'Low-gain goals: {self.low_gain_goals}\n'
            f'Consecutive low-gain goals: {self.consecutive_low_gain_goals}\n'
            f'Unmeasured goals: {self.unmeasured_goals}\n'
            f'Summed observed gain: {self.total_observed_gain:.3f} m²\n'
            f'Failed goals: {self.failed_goals}\n'
            f'Unreachable candidates: {self.unreachable_goals}\n'
            f'Data interruptions since last success: {self.data_interruptions}\n'
            f'Total navigation outcomes: {total_goals}\n'
            f'Navigation success rate: {success_rate:.2f}%\n'
            f'Total planned distance: '
            f'{self.total_planned_distance:.3f} m\n'
            f'============================================'
        )


    # Main autonomous exploration callback
    def exploration_callback(self):

        if self.exploration_fault is not None:
            self.change_state('FAULT')
            return

        # Check whether autonomous exploration is enabled
        enabled = self.get_parameter(
            'exploration_enabled'
        ).value

        if self.exploration_state in ('COMPLETED', 'INCOMPLETE'):
            return

        if not enabled:

            if self.gain_pending:
                self.finish_information_gain(None)
            self.gain_baseline = None
            self.consecutive_low_gain_goals = 0
            self.reset_completion_tracking()

            # Request cancellation if navigation is active
            if self.navigation_in_progress:

                self.abort_navigation('Autonomous exploration disabled.')

            elif not self.path_check_in_progress:

                self.path_check_result = None
                self.navigation_result = None

                self.change_state('WAITING')

            return

        # ---------------------------------------------------------
        # WAITING
        # ---------------------------------------------------------

        if self.exploration_state == 'WAITING':

            if self.exploration_ready():

                self.get_logger().info(
                    'All exploration systems are ready.'
                )

                self.change_state('SELECTING')

            return

        # ---------------------------------------------------------
        # SELECTING
        # ---------------------------------------------------------

        if self.exploration_state == 'SELECTING':

            if not self.exploration_ready():

                self.change_state('WAITING')

                return

            # Stop only with fresh evidence of remaining frontiers.
            if (self.consecutive_low_gain_goals >= self.max_consecutive_low_gain_goals
                    and self.frontier_clusters and self.completion_map_is_recent()):
                self.finish_exploration('INCOMPLETE',
                    f'{self.max_consecutive_low_gain_goals} consecutive measured low-gain goals; significant frontiers remain.')
                return

            # Generate candidates
            if not self.prepare_exploration_candidates():

                self.change_state('NO_CANDIDATES')

                return

            # Evaluate the first candidate
            self.check_next_candidate()

            return

        # ---------------------------------------------------------
        # CHECKING_PATH
        # ---------------------------------------------------------

        if self.exploration_state == 'CHECKING_PATH':

            if self.path_check_in_progress:
                return

            if self.path_check_result is not None:

                self.process_path_check_result()

            else:

                # Retry a temporarily unavailable path request
                self.check_next_candidate()

            return

        # ---------------------------------------------------------
        # NAVIGATING
        # ---------------------------------------------------------

        if self.exploration_state == 'NAVIGATING':

            self.process_navigation_result()

            return

        # ---------------------------------------------------------
        # SETTLING
        # ---------------------------------------------------------

        if self.exploration_state == 'SETTLING':

            if (
                self.get_state_duration()
                >= self.map_settling_time
            ):

                if self.gain_pending:
                    # Require a new map reception after the result.
                    latest = self.map_data
                    if (latest is self.gain_result_map
                            or not self.maps_are_fresh()
                            or time.monotonic() - self.last_map_time > 30.0
                            or not 0.0 <= (self.get_clock().now() - self.last_map_ros_time).nanoseconds / 1e9 <= self.max_map_age):
                        latest = None
                    self.finish_information_gain(latest)
                self.change_state('SELECTING')

            return

        # ---------------------------------------------------------
        # NO_CANDIDATES
        # ---------------------------------------------------------

        if self.exploration_state == 'NO_CANDIDATES':

            if self.evaluate_completion():
                return

            if (
                self.get_state_duration()
                >= self.retry_interval
            ):

                self.change_state('SELECTING')

            return

    # =============================================================
    # Exploration completion detection
    # =============================================================

    def reset_completion_tracking(self):
        self.frontier_free_count = 0
        self.frontier_free_since = None
        self.no_goal_since = None

    def completion_map_is_recent(self):
        if self.last_map_time is None or self.map_data is None:
            return False
        age = (self.get_clock().now() - self.last_map_ros_time).nanoseconds / 1e9
        return 0.0 <= age <= self.max_map_age and time.monotonic() - self.last_map_time <= 30.0

    def evaluate_completion(self):
        # Completion is only evaluated while no action is active.
        if self.path_check_in_progress or self.navigation_in_progress:
            return False
        if not self.exploration_ready():
            self.change_state('WAITING')
            return True

        now = self.get_clock().now()
        if self.no_goal_since is None:
            self.no_goal_since = now

        if not self.frontier_clusters and self.frontier_free_since is not None:
            duration = (now - self.frontier_free_since).nanoseconds / 1e9
            # Require a recent map reception as evidence of completion.
            recent_map = self.completion_map_is_recent()
            if (self.frontier_free_count >= self.completion_observations
                    and duration >= self.completion_duration and recent_map):
                self.finish_exploration('COMPLETED',
                    'No significant frontier clusters remain in recent maps.')
                return True

        elapsed = (now - self.no_goal_since).nanoseconds / 1e9
        if elapsed >= self.no_goal_timeout:
            self.finish_exploration('INCOMPLETE',
                'No reachable goal or sufficient completion evidence within retry period.')
            return True
        return False

    def finish_exploration(self, state, reason):
        self.change_state(state)
        self.get_logger().info(
            f'Exploration ended: {state}\n'
            f'Reason: {reason}\n'
            f'Remaining frontier cells: {len(self.frontier_cells)}\n'
            f'Remaining significant clusters: {len(self.frontier_clusters)}')
        self.display_exploration_statistics()

    # =============================================================
    # Failure handling and recovery
    # =============================================================

    # Record an unsuccessful exploration destination
    def record_failed_goal(self, candidate, reason):

        if candidate is None:
            return

        self.failed_goal_history.append({
            'x': candidate['x'],
            'y': candidate['y'],
            'time': self.get_clock().now().nanoseconds / 1e9,
            'reason': reason
        })

        self.get_logger().warning(
            f'Goal temporarily excluded: '
            f'({candidate["x"]:.3f}, '
            f'{candidate["y"]:.3f}) m\n'
            f'Reason: {reason}'
        )


    # Remove expired failed-goal records
    def remove_expired_failed_goals(self):

        current_time = self.get_clock().now().nanoseconds / 1e9

        self.failed_goal_history = [
            goal
            for goal in self.failed_goal_history
            if (
                current_time - goal['time']
                < self.failed_goal_cooldown
            )
        ]


    # Check whether a destination is temporarily excluded
    def is_failed_goal(self, world_x, world_y):

        self.remove_expired_failed_goals()

        for goal in self.failed_goal_history:

            distance = math.hypot(
                world_x - goal['x'],
                world_y - goal['y']
            )

            if distance <= self.failed_goal_radius:
                return True

        return False


    # =============================================================
    # Successful Goal Memory
    # =============================================================

    def record_successful_goal(self, candidate):
        if candidate is None:
            return
        self.remove_expired_successful_goals()
        self.successful_goal_history.append({
            'x': candidate['x'],
            'y': candidate['y'],
            'time': self.get_clock().now().nanoseconds / 1e9
        })
        self.get_logger().info(
            f'Successful goal temporarily excluded: '
            f'({candidate["x"]:.3f}, {candidate["y"]:.3f}) m; '
            f'radius: {self.successful_goal_radius:.2f} m; '
            f'cooldown: {self.successful_goal_cooldown:.0f} ROS seconds.'
        )

    def remove_expired_successful_goals(self):
        now = self.get_clock().now().nanoseconds / 1e9
        self.successful_goal_history = [
            goal for goal in self.successful_goal_history
            if 0.0 <= now - goal['time'] < self.successful_goal_cooldown
        ]

    def is_recent_successful_goal(self, world_x, world_y):
        return any(
            math.hypot(world_x - goal['x'], world_y - goal['y'])
            <= self.successful_goal_radius
            for goal in self.successful_goal_history
        )

    # =============================================================
    # Data Freshness Monitoring
    # =============================================================

    def config_parameter(self, name, default):
        # Configuration is read-only at runtime; restart to change it.
        value = self.declare_parameter(
            name, default, descriptor=ParameterDescriptor(read_only=True)).value
        if isinstance(default, str):
            valid = bool(value.strip())
        else:
            valid = math.isfinite(value) and value > 0
        if name == 'max_goal_cost':
            valid = 0 <= value <= 100
        if not valid:
            raise ValueError(f'Invalid exploration parameter: {name}={value}')
        return value

    def scan_callback(self, msg):
        # Check basic metadata and at least one usable finite return.
        self.last_scan_wall = None
        self.last_scan_stamp = None
        if (msg.header.frame_id != self.laser_frame or not msg.ranges
                or not math.isfinite(msg.angle_increment)
                or msg.angle_increment == 0.0
                or not 0.0 <= msg.range_min < msg.range_max
                or not any(math.isfinite(r) and msg.range_min <= r <= msg.range_max
                           for r in msg.ranges)):
            return
        self.last_scan_wall = time.monotonic()
        self.last_scan_stamp = msg.header.stamp

    def stamp_issue(self, stamp, limit, label):
        seconds = stamp.sec + stamp.nanosec / 1e9
        age = self.get_clock().now().nanoseconds / 1e9 - seconds
        if seconds <= 0 or not -self.max_tf_future <= age <= limit:
            return f'{label} timestamp age: {age:.3f} s'
        return None

    def scan_freshness_issue(self):
        if self.last_scan_wall is None:
            return 'Valid LiDAR scan unavailable'
        if time.monotonic() - self.last_scan_wall > self.max_scan_age:
            return 'LiDAR reception timeout'
        return self.stamp_issue(self.last_scan_stamp, self.max_scan_age, 'LiDAR')

    def odom_freshness_issue(self):
        try:
            transform = self.tf_buffer.lookup_transform(
                self.odom_frame, self.robot_frame, Time())
        except TransformException as error:
            return f'Odometry TF unavailable: {error}'
        return self.stamp_issue(transform.header.stamp, self.max_odom_tf_age, 'Odometry TF')

    def map_freshness_issue(self):
        if self.last_map_time is None:
            return 'SLAM map unavailable'
        if time.monotonic() - self.last_map_time > self.max_active_map_age:
            return 'SLAM map reception timeout'
        issue = self.stamp_issue(self.map_data.header.stamp, self.max_active_map_age, 'SLAM map')
        if issue:
            return issue
        if self.last_costmap_ros_time is None:
            return 'Global costmap unavailable'
        age = (self.get_clock().now() - self.last_costmap_ros_time).nanoseconds / 1e9
        wall_age = time.monotonic() - self.last_costmap_time
        if not 0.0 <= age <= self.max_costmap_age:
            return f'Global costmap reception age: {age:.3f} ROS seconds'
        if wall_age > self.max_costmap_wall_age:
            return f'Global costmap reception age: {wall_age:.3f} wall seconds'
        return self.stamp_issue(self.costmap_data.header.stamp, self.max_costmap_age, 'Global costmap')

    def localisation_freshness_issue(self):
        try:
            transform = self.tf_buffer.lookup_transform(
                self.map_frame, self.robot_frame, Time())
        except TransformException as error:
            return f'TF unavailable: {error}'
        now = self.get_clock().now().nanoseconds / 1e9
        stamp = transform.header.stamp.sec + transform.header.stamp.nanosec / 1e9
        age = now - stamp
        if now <= 0.0 or stamp <= 0.0:
            return 'ROS clock or TF timestamp unavailable'
        if not -self.max_tf_future <= age <= self.max_tf_age:
            return f'TF timestamp age: {age:.3f} ROS seconds'
        return None

    def maps_are_fresh(self):
        return self.map_freshness_issue() is None

    def localisation_is_fresh(self):
        return self.localisation_freshness_issue() is None

    def freshness_issue(self):
        issues = (self.map_freshness_issue(), self.localisation_freshness_issue(),
                  self.scan_freshness_issue(), self.odom_freshness_issue())
        return '; '.join(issue for issue in issues if issue) or None

    def exploration_data_is_fresh(self):
        issue = self.freshness_issue()
        now = time.monotonic()
        if issue and now - self.last_freshness_warning >= 5.0:
            self.get_logger().warning(f'Exploration data unavailable: {issue}')
            self.last_freshness_warning = now
        return issue is None


    # Initialise the path planning watchdog
    def initialise_path_watchdog(self):

        self.path_request_time = time.monotonic()

        self.path_cancel_requested = False
        self.path_cancel_time = None


    # =============================================================
    # Navigation Progress Monitoring
    # =============================================================

    def initialise_navigation_watchdog(self):
        now = self.get_clock().now()
        self.navigation_request_time = time.monotonic()
        self.last_progress_time = now
        self.last_approach_time = now
        self.last_feedback_wall = None
        self.freshness_failure_since = None
        self.progress_pose = None
        self.best_remaining_distance = math.inf
        self.navigation_cancel_time = None
        self.abort_reason = None

    def update_navigation_progress(self):
        if not self.navigation_in_progress:
            return
        now = self.get_clock().now()

        if self.odom_freshness_issue() is not None:
            return

        # Use odometry for physical movement, avoiding SLAM map corrections.
        try:
            transform = self.tf_buffer.lookup_transform(
                self.odom_frame, self.robot_frame, Time())
            pose = (transform.transform.translation.x,
                    transform.transform.translation.y,
                    self.quaternion_to_yaw(transform.transform.rotation))
            if self.progress_pose is None:
                self.progress_pose = pose
            else:
                x, y, yaw = self.progress_pose
                angle = abs(math.atan2(math.sin(pose[2] - yaw),
                                       math.cos(pose[2] - yaw)))
                if (math.hypot(pose[0] - x, pose[1] - y)
                        >= self.min_translation_progress
                        or angle >= self.min_angular_progress):
                    self.last_progress_time = now
                    self.progress_pose = pose
        except TransformException:
            pass

        # Independently require progress towards the destination.
        if self.navigation_feedback is None:
            return
        distance = self.navigation_feedback['distance_remaining']
        if not math.isfinite(distance) or distance <= 0.0:
            return
        if math.isinf(self.best_remaining_distance):
            self.best_remaining_distance = distance
        elif self.best_remaining_distance - distance >= self.min_navigation_progress:
            self.best_remaining_distance = distance
            self.last_approach_time = now
            self.last_progress_time = now


    # Request cancellation of an active path planning action
    def cancel_path_check(self):

        if not self.path_check_in_progress:
            return False

        if self.path_goal_handle is None:
            return False

        if self.path_cancel_requested:
            return False

        self.path_cancel_requested = True

        if self.path_cancel_time is None:
            self.path_cancel_time = time.monotonic()

        try:

            future = (
                self.path_goal_handle.cancel_goal_async()
            )

            future.add_done_callback(
                lambda future, handle=self.path_goal_handle: (
                    self.path_cancel_response_callback(future)
                    if self.path_goal_handle is handle else None)
            )

        except Exception as error:

            self.enter_fault_state(
                f'Path cancellation failed: {error}'
            )

            return False

        self.get_logger().warning(
            'Path planning cancellation requested.'
        )

        return True


    # Process the path cancellation response
    def path_cancel_response_callback(self, future):

        try:

            response = future.result()

        except Exception as error:

            self.enter_fault_state(
                f'Path cancellation response failed: {error}'
            )

            return

        if len(response.goals_canceling) > 0:

            self.get_logger().info(
                'Path cancellation accepted.'
            )

        elif self.path_check_in_progress:

            self.get_logger().warning(
                'Path cancellation was not accepted. '
                'Waiting for the final action result.'
            )


    # Request navigation cancellation following a failure
    def abort_navigation(self, reason):

        if not self.navigation_in_progress:
            return

        if self.abort_reason is None:

            self.abort_reason = reason

            self.get_logger().warning(
                f'Aborting navigation: {reason}'
            )

        if self.navigation_cancel_time is None:

            self.navigation_cancel_time = time.monotonic()

        # If acceptance is still pending, the watchdog
        # will attempt cancellation again later
        if self.navigation_goal_handle is not None:

            self.cancel_navigation()


    # Enter a fault state without dispatching additional goals
    def enter_fault_state(self, reason):

        if self.exploration_fault is None:

            self.exploration_fault = reason

            self.get_logger().error(
                f'Exploration fault: {reason}\n'
                f'Further exploration goals are disabled.'
            )

        self.change_state('FAULT')


    # Monitor path planning for failures and timeouts
    def monitor_path_planning(self):

        if not self.path_check_in_progress:
            return

        if self.path_request_time is None:
            return

        current_time = time.monotonic()

        elapsed = (
            current_time - self.path_request_time
        )

        # Cancel planning if exploration is disabled
        enabled = self.get_parameter(
            'exploration_enabled'
        ).value

        cancellation_required = (
            not enabled
            or self.freshness_issue() is not None
            or elapsed >= self.path_timeout
            or self.exploration_fault is not None
        )

        if cancellation_required:

            if self.path_cancel_time is None:

                self.path_cancel_time = current_time

            if self.path_goal_handle is not None:

                self.cancel_path_check()

        # Do not assume an unresolved action has stopped
        if self.path_cancel_time is not None:

            cancellation_elapsed = (
                current_time - self.path_cancel_time
            )

            if (
                cancellation_elapsed
                >= self.cancellation_timeout
            ):

                self.enter_fault_state(
                    'Path planning action did not terminate.'
                )


    # Monitor navigation for failures and timeouts
    def monitor_navigation(self):

        if not self.navigation_in_progress:
            return

        if self.navigation_request_time is None:
            return

        current_time = time.monotonic()

        now = self.get_clock().now()
        elapsed = (now - self.navigation_start_time).nanoseconds / 1e9

        enabled = self.get_parameter(
            'exploration_enabled'
        ).value

        # Monitor persistent data interruptions using a bounded wall-clock grace period.
        issue = self.freshness_issue()
        if issue is None:
            self.freshness_failure_since = None
        elif self.freshness_failure_since is None:
            self.freshness_failure_since = current_time
            self.get_logger().warning(f'Temporary data interruption: {issue}')

        # Check whether exploration should stop
        if not enabled:

            self.abort_navigation(
                'Autonomous exploration disabled.'
            )

        elif self.exploration_fault is not None:

            self.abort_navigation(
                self.exploration_fault
            )

        elif (issue is not None and
              current_time - self.freshness_failure_since >= self.freshness_grace_wall):
            self.abort_navigation(f'Data interruption: {issue}')

        elif (current_time - (self.last_feedback_wall
              if self.last_feedback_wall is not None
              else self.navigation_request_time) >= self.feedback_timeout):

            self.abort_navigation('Navigation feedback timeout.')

        elif elapsed >= self.navigation_timeout or current_time - self.navigation_request_time >= self.navigation_timeout:

            self.abort_navigation(
                'Navigation timeout exceeded.'
            )

        else:

            self.update_navigation_progress()

            if self.last_progress_time is not None:

                no_progress_time = (
                    (now - self.last_progress_time).nanoseconds / 1e9
                )

                if (
                    no_progress_time
                    >= self.progress_timeout
                ):

                    self.abort_navigation(
                        'Insufficient navigation progress.'
                    )

            if (self.last_approach_time is not None and
                    (now - self.last_approach_time).nanoseconds / 1e9
                    >= self.goal_approach_timeout):
                self.abort_navigation('No sustained progress towards goal.')

            if self.navigation_feedback is not None:

                recoveries = self.navigation_feedback[
                    'number_of_recoveries'
                ]

                if recoveries >= self.max_recoveries:

                    self.abort_navigation(
                        'Maximum recovery count reached.'
                    )

        # Continue cancellation if acceptance was delayed
        if self.abort_reason is not None:

            if self.navigation_goal_handle is not None:

                self.cancel_navigation()

        # Monitor whether cancellation actually terminates
        # the navigation action
        if self.navigation_cancel_time is not None:

            cancellation_elapsed = (
                current_time
                - self.navigation_cancel_time
            )

            if (
                cancellation_elapsed
                >= self.cancellation_timeout
            ):

                self.enter_fault_state(
                    'Navigation action did not terminate.'
                )


    # Independent watchdog callback
    def failure_watchdog_callback(self):

        self.remove_expired_failed_goals()

        self.monitor_path_planning()

        self.monitor_navigation()

    # =============================================================
    # Occupancy Grid Processing
    # =============================================================

    # Convert occupancy grid data into a two-dimensional grid
    def process_map(self):

        self.width = self.map_data.info.width
        self.height = self.map_data.info.height
        self.resolution = self.map_data.info.resolution

        # Convert the one-dimensional array into a list
        data = list(self.map_data.data)

        # Convert the list into a two-dimensional grid
        self.grid = []

        for y in range(self.height):

            start_index = y * self.width
            end_index = start_index + self.width

            row = data[start_index:end_index]

            self.grid.append(row)

    # Check whether a cell is inside the map boundaries
    def is_valid_cell(self, x, y):

        return (
            0 <= x < self.width
            and
            0 <= y < self.height
        )


    # Check whether a cell is free
    def is_free(self, x, y):

        if not self.is_valid_cell(x, y):
            return False

        return self.grid[y][x] == self.FREE


    # Check whether a cell is occupied
    def is_occupied(self, x, y):

        if not self.is_valid_cell(x, y):
            return False

        return self.grid[y][x] == self.OCCUPIED


    # Check whether a cell is unknown
    def is_unknown(self, x, y):

        if not self.is_valid_cell(x, y):
            return False

        return self.grid[y][x] == self.UNKNOWN

    # =============================================================
    # Frontier Cell Classification
    # =============================================================

    # Check whether a cell is a frontier
    def is_frontier(self, x, y):

        # A frontier must be a known free cell
        if not self.is_free(x, y):
            return False

        # Examine the four neighbouring cells
        for dx, dy in self.neighbours_4:

            neighbour_x = x + dx
            neighbour_y = y + dy

            # Check whether the neighbour is unknown
            if self.is_unknown(neighbour_x, neighbour_y):
                return True

        return False


    # =============================================================
    # RViz2 Visualisation
    # =============================================================

    def make_marker(self, namespace, marker_id, marker_type, colour, scale):
        marker = Marker()
        marker.header.frame_id = self.map_frame
        marker.header.stamp = self.get_clock().now().to_msg()
        marker.ns = namespace
        marker.id = marker_id
        marker.type = marker_type
        marker.action = Marker.ADD
        marker.pose.orientation.w = 1.0
        marker.scale.x, marker.scale.y, marker.scale.z = scale
        marker.color = ColorRGBA(r=colour[0], g=colour[1], b=colour[2], a=colour[3])
        return marker

    def publish_exploration_markers(self):
        if self.map_data is None:
            return

        markers = MarkerArray()
        # Clear old markers on this dedicated topic before redrawing.
        clear = Marker()
        clear.header.frame_id = self.map_frame
        clear.action = Marker.DELETEALL
        markers.markers.append(clear)

        # All frontier cells, including small clusters.
        size = self.resolution * 0.8
        cells = self.make_marker('frontiers', 0, Marker.CUBE_LIST,
                                 (0.0, 1.0, 1.0, 0.8), (size, size, 0.025))
        for gx, gy in self.frontier_cells:
            x, y = self.grid_to_world(gx, gy)
            cells.points.append(Point(x=x, y=y, z=0.06))
        markers.markers.append(cells)

        # Colour significant clusters independently.
        palette = [(1., .4, .1, 1.), (.5, .2, 1., 1.),
                   (.2, .7, 1., 1.), (1., .3, .7, 1.)]
        for i, cluster in enumerate(self.frontier_clusters):
            marker = self.make_marker('clusters', i, Marker.SPHERE_LIST,
                                      palette[i % len(palette)], (size, size, size))
            for gx, gy in cluster:
                x, y = self.grid_to_world(gx, gy)
                marker.points.append(Point(x=x, y=y, z=0.12))
            markers.markers.append(marker)

        # Candidates from the most recent selection cycle.
        for i, candidate in enumerate(self.candidate_goals):
            marker = self.make_marker('candidates', i, Marker.SPHERE,
                                      (1., 1., 0., .9), (.16, .16, .16))
            marker.pose.position = Point(x=float(candidate['x']),
                                         y=float(candidate['y']), z=.20)
            markers.markers.append(marker)

        # Active navigation destination: downward arrow.
        if self.navigation_in_progress and self.navigation_candidate is not None:
            candidate = self.navigation_candidate
            x, y = float(candidate['x']), float(candidate['y'])
            marker = self.make_marker('active_goal', 0, Marker.ARROW,
                                      (0., 1., 0., 1.), (.07, .15, .20))
            marker.points = [Point(x=x, y=y, z=.85), Point(x=x, y=y, z=.12)]
            markers.markers.append(marker)

        # Temporarily excluded goal regions.
        self.remove_expired_failed_goals()
        diameter = 2.0 * self.failed_goal_radius
        for i, goal in enumerate(self.failed_goal_history):
            marker = self.make_marker('failed_goals', i, Marker.CYLINDER,
                                      (1., 0., 0., .25), (diameter, diameter, .02))
            marker.pose.position = Point(x=float(goal['x']), y=float(goal['y']), z=.04)
            markers.markers.append(marker)

        # Status text above the robot, only when localisation is available.
        if self.update_robot_pose():
            marker = self.make_marker('status', 0, Marker.TEXT_VIEW_FACING,
                                      (1., 1., 1., 1.), (0., 0., .18))
            marker.pose.position = Point(x=self.robot_x, y=self.robot_y, z=.95)
            marker.text = (f'{self.exploration_state} | Clusters: {len(self.frontier_clusters)}\n'
                           f'Success: {self.successful_goals} | Failed: {self.failed_goals}')
            markers.markers.append(marker)

        self.marker_publisher.publish(markers)


# =============================================================
# Node Entry Point
# =============================================================

def main(args=None):

    # Keep ROS communication alive during normal SIGINT/SIGTERM cancellation.
    rclpy.init(args=args, signal_handler_options=SignalHandlerOptions.NO)
    stop_requested = False

    def request_stop(signum, frame):
        nonlocal stop_requested
        stop_requested = True

    previous_int = signal.signal(signal.SIGINT, request_stop)
    previous_term = signal.signal(signal.SIGTERM, request_stop)
    node = None
    try:
        node = FrontierExplorationNode()
        while rclpy.ok() and not stop_requested:
            rclpy.spin_once(node, timeout_sec=0.1)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        try:
            if node is not None and rclpy.ok():
                node.set_parameters([Parameter('exploration_enabled', value=False)])
                deadline = time.monotonic() + node.cancellation_timeout
                while (rclpy.ok() and time.monotonic() < deadline
                       and (node.navigation_in_progress or node.path_check_in_progress)):
                    node.failure_watchdog_callback()
                    rclpy.spin_once(node, timeout_sec=0.1)
        finally:
            if node is not None:
                if node.navigation_in_progress or node.path_check_in_progress:
                    node.get_logger().error(
                        'Action termination unconfirmed. Use independent motor stop.')
                node.destroy_node()
            if rclpy.ok():
                rclpy.shutdown()
            signal.signal(signal.SIGINT, previous_int)
            signal.signal(signal.SIGTERM, previous_term)


if __name__ == '__main__':
    main()