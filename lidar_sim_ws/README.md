# lidar_sim_v3 — Leo Rover autonomous LiDAR navigation (simulation)

This workspace is the **LiDAR, online mapping and autonomous navigation** part of the team architecture. It runs on a single Ubuntu laptop/NUC in Gazebo Harmonic with ROS 2 Jazzy. The simulated Leo Rover explores a static environment using a virtual RPLIDAR A2-M12, without loading a map or receiving manual navigation goals. No physical rover or LiDAR is required.

```text
 Gazebo / Leo Rover                 ROS 2 (same computer)
 ┌─────────────────────┐           ┌──────────────────────────────┐
 │ Virtual LiDAR       │── /scan ─▶│ SLAM Toolbox → /map          │
 │ Odometry            │── /odom ─▶│ TF / localisation            │
 │                     │           │          ↓                   │
 │                     │           │ Python frontier exploration  │
 │                     │           │          ↓ navigation goals  │
 │                     │           │ Nav2 planner + controller    │
 │ Motors              │◀─ /cmd_vel│ Smoother → Collision Monitor │
 └─────────────────────┘           └──────────────────────────────┘
                 ros_gz_bridge       RViz2: map, robot, paths, frontiers
```

| Package | Responsibility |
|---|---|
| `leo_lidar_description` | Leo Rover Xacro model, virtual LiDAR and optional camera |
| `leo_sim_bringup` | Python launch files for Gazebo, robot spawning, bridges and robot state publisher |
| `leo_sim_worlds` | Static test environment with four walls and five obstacles |
| `leo_mapping` | Online asynchronous SLAM Toolbox launch and configuration |
| `leo_navigation` | Nav2 launch and configuration (planning, control, recovery and collision monitoring) |
| `leo_exploration` | Python frontier detection, clustering, goal selection, navigation and termination |

The earlier `leo_interfaces` and `leo_lidar_processing` packages provide custom directional obstacle measurements, but are not required by the autonomous navigation pipeline, which uses `/scan` directly. Movement-test nodes are not launched during exploration.

## The interface

| Topic | Type | Content |
|---|---|---|
| `/scan` | `sensor_msgs/msg/LaserScan` | 360° LiDAR, 1,800 samples, nominal 12 Hz simulation time |
| `/odom` | `nav_msgs/msg/Odometry` | Robot odometry |
| `/clock` | `rosgraph_msgs/msg/Clock` | Gazebo simulation clock |
| `/map` | `nav_msgs/msg/OccupancyGrid` | Online occupancy grid, 0.05 m/cell |
| `/tf`, `/tf_static` | `tf2_msgs/msg/TFMessage` | Robot and localisation transforms |
| `/robot_description` | `std_msgs/msg/String` | Robot URDF |
| `/global_costmap/costmap` | `nav_msgs/msg/OccupancyGrid` | Global navigation costs |
| `/local_costmap/costmap` | `nav_msgs/msg/OccupancyGrid` | Nearby navigation costs |
| `/plan` | `nav_msgs/msg/Path` | Global planned path |
| `/cmd_vel_nav` | `geometry_msgs/msg/Twist` | Nav2 velocity commands |
| `/cmd_vel_smoothed` | `geometry_msgs/msg/Twist` | Smoothed commands |
| `/cmd_vel` | `geometry_msgs/msg/Twist` | Final commands to Gazebo, after collision monitoring |
| `/leo/exploration_markers` | `visualization_msgs/msg/MarkerArray` | Frontiers, clusters, goals and exploration status |
| `/collision_monitor_state` | `nav2_msgs/msg/CollisionMonitorState` | Collision monitor state changes |

| Action / control | Type | Use |
|---|---|---|
| `/compute_path_to_pose` | `nav2_msgs/action/ComputePathToPose` | Check destination reachability |
| `/navigate_to_pose` | `nav2_msgs/action/NavigateToPose` | Execute autonomous navigation goals |
| `exploration_enabled` | Boolean parameter on `/frontier_exploration_node` | Enable or disable autonomous exploration |

TF chain: `map → odom → base_footprint → base_link → laser`. SLAM Toolbox supplies `map → odom`, Gazebo supplies odometry, and robot_state_publisher supplies the robot geometry transforms. The laser is mounted 0.15 m forward and 0.10 m above `base_link` (not the ground).

## Prerequisites

Ubuntu 24.04 LTS, ROS 2 Jazzy and Gazebo Harmonic. Install ROS 2 Jazzy Desktop using the official instructions if it is not already installed: https://docs.ros.org/en/jazzy/Installation/Ubuntu-Install-Debs.html . The following commands assume the ROS apt repository is configured. Install only the groups you are missing.

### Build tools

```bash
sudo apt update
sudo apt install git python3-colcon-common-extensions python3-rosdep
```

### Gazebo and ROS bridges

```bash
sudo apt install ros-jazzy-ros-gz
```

### Leo Rover model and Gazebo assets

```bash
sudo apt install ros-jazzy-leo-description ros-jazzy-leo-gz-bringup ros-jazzy-leo-gz-worlds
```

### Robot description and visualisation

```bash
sudo apt install ros-jazzy-xacro ros-jazzy-robot-state-publisher ros-jazzy-rviz2
```

### Mapping and navigation

```bash
sudo apt install ros-jazzy-slam-toolbox ros-jazzy-navigation2 ros-jazzy-nav2-bringup
```

## Build / install

The repository must contain the final `src/` packages and `rviz/leo_exploration.rviz` alongside this README. Copy or clone that workspace directory to `~/lidar_sim_v3` (the exact team repository URL and subdirectory must be supplied by the maintainer).

```text
lidar_sim_v3/
├── README.md
├── src/
│   ├── leo_lidar_description/
│   ├── leo_sim_bringup/
│   ├── leo_sim_worlds/
│   ├── leo_mapping/
│   ├── leo_navigation/
│   └── leo_exploration/
└── rviz/
    └── leo_exploration.rviz
```

Each package must include its original `package.xml`, build metadata, resource marker, Python modules and installed assets as applicable. Do not copy only the node scripts.

```bash
cd ~/lidar_sim_v3
source /opt/ros/jazzy/setup.bash
# If rosdep has never been initialised on this machine:
# sudo rosdep init
rosdep update
rosdep install --from-paths src --ignore-src -r -y
colcon build --symlink-install
source install/setup.bash
```

Use a fresh terminal without sourcing the old development workspace. Do not copy `build/`, `install/` or `log/` from another computer.

## Start the simulation

Open six terminals. In **each terminal**, run:

```bash
source /opt/ros/jazzy/setup.bash
source ~/lidar_sim_v3/install/setup.bash
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
```

This isolates discovery to the local computer. Use the same ROS domain in every terminal; this standalone simulation does not require the team's physical-robot domain.

### Terminal 1 — Gazebo

```bash
ros2 launch leo_sim_bringup simulation.launch.py \
    sim_world:="$(ros2 pkg prefix --share leo_sim_worlds)/worlds/static_environment.sdf" \
    enable_camera:=false
```

Wait for the Leo Rover to spawn. Press Play if Gazebo is paused. The camera is disabled to reduce computational load; LiDAR, IMU, odometry and TF remain available.

### Terminal 2 — RViz2

```bash
rviz2 -d ~/lidar_sim_v3/rviz/leo_exploration.rviz \
    --ros-args -p use_sim_time:=true
```

### Terminal 3 — SLAM Toolbox

```bash
ros2 launch leo_mapping mapping.launch.py
```

Wait for the initial occupancy grid in RViz2. SLAM generates it from the stationary robot's LiDAR; no saved map is loaded. Do not move the robot manually.

### Terminal 5 — Nav2

```bash
ros2 launch leo_navigation navigation.launch.py
```

Wait for managed nodes to become active and both costmaps to appear in RViz2.

### Terminal 6 — Frontier exploration

```bash
ros2 run leo_exploration frontier_exploration_node \
    --ros-args -p use_sim_time:=true -p exploration_enabled:=false
```

Wait for the map and global costmap reception messages. The node remains stationary while disabled.

### Terminal 4 — Enable exploration

```bash
ros2 param set /frontier_exploration_node exploration_enabled true
```

The rover now selects its own destinations. RViz2 shows the map, costmaps, planned path and frontier markers. Do not use RViz's 2D Goal Pose or teleoperation while autonomous exploration is enabled.

## How exploration works

The Python node detects free cells adjacent to unknown space, groups connected frontiers, selects nearby free destinations with sufficient clearance and asks Nav2 to compute a reachable path. Nav2 executes the chosen goal while SLAM continues mapping. After navigation, the node evaluates information gain and repeats selection. Recent successful and failed destinations are temporarily excluded to reduce repetitive attempts.

| State | Meaning |
|---|---|
| `WAITING` | Disabled or waiting for required data |
| `SELECTING` / `CHECKING_PATH` | Select and validate a candidate |
| `NAVIGATING` | Nav2 is executing the goal |
| `SETTLING` | Wait for updated map information |
| `NO_CANDIDATES` | Retry or evaluate termination |
| `COMPLETED` | No significant frontier clusters remain across recent map observations |
| `INCOMPLETE` | Progress or navigation limits reached |
| `FAULT` | System problem prevents safe continuation |

`Goal succeeded` in Nav2 means one destination was reached, not that exploration has completed. Look for `Exploration ended: COMPLETED` in Terminal 6. Final statistics include navigation outcomes, information gain and remaining frontiers.

## Stop / restart

In Terminal 4:

```bash
ros2 param set /frontier_exploration_node exploration_enabled false
```

Wait for any active goal to finish cancellation and confirm the robot is stationary. If unexpected movement continues, pause Gazebo. Stop with Ctrl+C in Terminals 6, 5, 3, 2, then 1. For a fresh map, restart the full launch sequence; do not load a saved map. Do not assume restarting only the exploration node resets SLAM.

## Settings

| File (relative to `src/`) | Main settings |
|---|---|
| `leo_lidar_description/urdf/rplidar.xacro` | Virtual laser geometry and scan parameters |
| `leo_lidar_description/urdf/leo_lidar_sim.urdf.xacro` | Robot model and laser placement |
| `leo_lidar_description/urdf/leo_macros.xacro` | Local Leo model macros and optional camera |
| `leo_sim_bringup/launch/simulation.launch.py` | World, LiDAR placement, camera argument |
| `leo_sim_bringup/launch/spawn_robot.launch.py` | Robot spawning and ROS–Gazebo bridges |
| `leo_sim_worlds/worlds/static_environment.sdf` | Static environment and physics |
| `leo_mapping/config/slam_params.yaml` | SLAM resolution, frames, scan topic, TF settings |
| `leo_navigation/config/nav2_params.yaml` | Planner, controller, costmaps, velocity and collision monitor |
| `leo_exploration/leo_exploration/frontier_exploration_node.py` | Frontier selection, watchdogs, information gain and termination |

| Parameter | Baseline |
|---|---|
| LiDAR | 360°, 1,800 samples, 12 Hz, 0.15–16 m |
| World | 9.8 × 9.8 m interior, five static obstacles |
| Map / costmap resolution | 0.05 m |
| Planner / controller | NavFn (A*), MPPI (DiffDrive) |
| Maximum forward / angular speed | 0.50 m/s / 0.90 rad/s |
| Maximum reverse speed magnitude | 0.10 m/s |
| Robot footprint | Square ±0.22 m, 0.03 m padding |
| Local / global inflation radius | 0.70 / 0.45 m |
| Minimum frontier cluster size | 5 cells |
| Successful goal exclusion | 0.60 m for 90 simulation seconds |
| Failed goal exclusion | 0.50 m for 60 simulation seconds |
| Productive information gain threshold | 0.10 m² |
| Consecutive low-gain / navigation failure limits | 5 / 5 |
| No-goal timeout | 120 simulation seconds |

Keep the final working YAML and Python files unchanged to reproduce the baseline. Rebuild after changing installed assets or package metadata.

## Troubleshooting

| Symptom | What to do |
|---|---|
| Package not found | Source Jazzy and the new workspace; install missing dependencies and rebuild. |
| No map in RViz2 | Ensure Gazebo is playing, SLAM is running and RViz fixed frame is `map`. |
| No costmaps | Wait for Nav2 activation; check Terminal 5 for errors. |
| Robot remains stationary | Check that exploration was enabled and the node received map and costmap. |
| ROS discovery fails | Use the same domain and `LOCALHOST` in all terminals; stop old processes before restarting. |
| Simulation runs slowly | Keep `enable_camera:=false`; minimise unused GUI windows. Simulation time can run slower than wall time. |
| TF extrapolation errors | Check simulation time consistency and the final SLAM/Nav2 configuration. The tested SLAM configuration uses `restamp_tf: true`. Persistent errors require investigation rather than bypassing safety checks. |
| Robot stuck or unexpected movement | Disable exploration, wait for cancellation, and pause Gazebo if needed. Do not send competing velocity commands. |
| RViz warnings during startup | Wait for the corresponding publishers; persistent errors after startup need investigation. |

## Limitations

- This is a simulation of static obstacles on flat terrain, not a validated physical-rover deployment. The virtual LiDAR does not reproduce all real sensor noise, material effects or occlusion behaviour.
- Camera-based perception, dynamic obstacle testing and manipulation are outside this workspace's scope.
- Frontier completion means no significant clusters remain, not guaranteed complete coverage. Small or inaccessible unknown regions may remain.
- Low-gain termination can stop exploration prematurely; the threshold is provisional. Information gain is an estimate from map changes and summed gain is not necessarily unique area.
- Goal cooldowns reduce but do not eliminate revisits. TF timing errors and navigation failures can still occur.
- Collision monitoring is not a certified safety system. Physical deployment requires real sensor, TF, footprint, velocity and emergency-stop validation, and a suitable network configuration instead of localhost-only discovery.
- The original `lidar_sim_v2` workflow was run successfully; this clean workspace and its dependency installation have not yet been independently tested on a fresh machine. Exact reproduction requires the final source/configuration snapshot and matching upstream package versions.
