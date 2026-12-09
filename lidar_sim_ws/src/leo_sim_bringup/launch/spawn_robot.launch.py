import os

from ament_index_python.packages import get_package_share_directory

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration

from launch_ros.actions import Node

import xacro


def spawn_robot(context):

    # Locate our custom robot description package
    description_package = get_package_share_directory(
        'leo_lidar_description'
    )

    # Locate our main Xacro file
    xacro_file = os.path.join(
        description_package,
        'urdf',
        'leo_lidar_sim.urdf.xacro'
    )

    # Obtain LiDAR mounting coordinates
    lidar_x = LaunchConfiguration('lidar_x').perform(context)
    lidar_y = LaunchConfiguration('lidar_y').perform(context)
    lidar_z = LaunchConfiguration('lidar_z').perform(context)

    # Optional camera configuration
    enable_camera = LaunchConfiguration('enable_camera').perform(context).lower()
    if enable_camera not in ('true', 'false'):
        raise ValueError('enable_camera must be true or false')
    camera_enabled = enable_camera == 'true'

    # Convert Xacro into URDF
    robot_description = xacro.process_file(
        xacro_file,
        mappings={
            'lidar_x': lidar_x,
            'lidar_y': lidar_y,
            'lidar_z': lidar_z,
            'enable_camera': enable_camera
        }
    ).toxml()

    # Robot state publisher
    robot_state_publisher = Node(
        package='robot_state_publisher',
        executable='robot_state_publisher',
        name='robot_state_publisher',
        output='screen',
        parameters=[
            {
                'use_sim_time': True,
                'robot_description': robot_description
            }
        ]
    )

    # Spawn Leo Rover in Gazebo
    leo_rover = Node(
        package='ros_gz_sim',
        executable='create',
        name='ros_gz_sim_create',
        output='screen',
        arguments=[
            '-topic', 'robot_description',
            '-name', 'leo_rover',
            '-z', '1.65'
        ]
    )

    # ROS-Gazebo topic bridge
    bridge_arguments = [
        '/cmd_vel@geometry_msgs/msg/Twist]gz.msgs.Twist',
        '/odom@nav_msgs/msg/Odometry[gz.msgs.Odometry',
        '/tf@tf2_msgs/msg/TFMessage[gz.msgs.Pose_V',
        '/imu/data_raw@sensor_msgs/msg/Imu[gz.msgs.IMU',
        '/joint_states@sensor_msgs/msg/JointState[gz.msgs.Model',
        '/scan@sensor_msgs/msg/LaserScan[gz.msgs.LaserScan'
    ]
    if camera_enabled:
        bridge_arguments.append(
            '/camera/camera_info@sensor_msgs/msg/CameraInfo[gz.msgs.CameraInfo'
        )

    topic_bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        name='parameter_bridge',
        output='screen',
        arguments=bridge_arguments
    )

    actions = [robot_state_publisher, leo_rover, topic_bridge]

    # Optional camera image bridge
    if camera_enabled:
        actions.append(Node(
            package='ros_gz_image',
            executable='image_bridge',
            name='image_bridge',
            output='screen',
            arguments=['/camera/image_raw']
        ))

    return actions


def generate_launch_description():

    return LaunchDescription([

        DeclareLaunchArgument(
            'lidar_x',
            default_value='0.15',
            description='LiDAR X position relative to base_link'
        ),

        DeclareLaunchArgument(
            'lidar_y',
            default_value='0.0',
            description='LiDAR Y position relative to base_link'
        ),

        DeclareLaunchArgument(
            'lidar_z',
            default_value='0.10',
            description='LiDAR Z position relative to base_link'
        ),

        DeclareLaunchArgument(
            'enable_camera',
            default_value='true',
            choices=['true', 'false'],
            description='Enable the simulated camera and its bridges'
        ),

        OpaqueFunction(function=spawn_robot)

    ])
