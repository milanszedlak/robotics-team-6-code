import os

from ament_index_python.packages import get_package_share_directory

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.actions import IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration

from launch_ros.actions import Node


def generate_launch_description():

    # Locate the required ROS 2 packages
    gazebo_package = get_package_share_directory(
        'ros_gz_sim'
    )

    worlds_package = get_package_share_directory(
        'leo_gz_worlds'
    )

    bringup_package = get_package_share_directory(
        'leo_sim_bringup'
    )

    # Default simulation world
    default_world = os.path.join(
        worlds_package,
        'worlds',
        'leo_empty.sdf'
    )

    # Declare configurable simulation arguments
    sim_world = DeclareLaunchArgument(
        'sim_world',
        default_value=default_world,
        description='Path to the Gazebo world file'
    )

    lidar_x = DeclareLaunchArgument(
        'lidar_x',
        default_value='0.15',
        description='LiDAR X position relative to base_link'
    )

    lidar_y = DeclareLaunchArgument(
        'lidar_y',
        default_value='0.0',
        description='LiDAR Y position relative to base_link'
    )

    lidar_z = DeclareLaunchArgument(
        'lidar_z',
        default_value='0.10',
        description='LiDAR Z position relative to base_link'
    )

    # Start Gazebo
    gazebo = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(
                gazebo_package,
                'launch',
                'gz_sim.launch.py'
            )
        ),
        launch_arguments={
            'gz_args': LaunchConfiguration('sim_world')
        }.items()
    )

    # Spawn our LiDAR-equipped Leo Rover
    spawn_robot = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(
                bringup_package,
                'launch',
                'spawn_robot.launch.py'
            )
        ),
        launch_arguments={
            'lidar_x': LaunchConfiguration('lidar_x'),
            'lidar_y': LaunchConfiguration('lidar_y'),
            'lidar_z': LaunchConfiguration('lidar_z')
        }.items()
    )

    # Bridge Gazebo simulation time to ROS 2
    clock_bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        name='clock_bridge',
        output='screen',
        arguments=[
            '/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock'
        ]
    )

    return LaunchDescription([
        sim_world,
        lidar_x,
        lidar_y,
        lidar_z,
        gazebo,
        spawn_robot,
        clock_bridge
    ])
