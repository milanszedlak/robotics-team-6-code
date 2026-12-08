import os

from ament_index_python.packages import get_package_share_directory

from launch import LaunchDescription

from launch.actions import DeclareLaunchArgument
from launch.actions import IncludeLaunchDescription
from launch.actions import GroupAction

from launch.conditions import IfCondition

from launch.launch_description_sources import PythonLaunchDescriptionSource

from launch.substitutions import LaunchConfiguration


def generate_launch_description():

    # =============================================================
    # Package Locations
    # =============================================================

    leo_real_bringup_dir = get_package_share_directory(
        'leo_real_bringup'
    )

    leo_mapping_dir = get_package_share_directory(
        'leo_mapping'
    )

    leo_navigation_dir = get_package_share_directory(
        'leo_navigation'
    )

    leo_exploration_dir = get_package_share_directory(
        'leo_exploration'
    )

    # =============================================================
    # Launch File Locations
    # =============================================================

    lidar_launch_file = os.path.join(
        leo_real_bringup_dir,
        'launch',
        'lidar.launch.py'
    )

    mapping_launch_file = os.path.join(
        leo_mapping_dir,
        'launch',
        'mapping.launch.py'
    )

    navigation_launch_file = os.path.join(
        leo_navigation_dir,
        'launch',
        'navigation.launch.py'
    )

    exploration_launch_file = os.path.join(
        leo_exploration_dir,
        'launch',
        'exploration.launch.py'
    )

    # =============================================================
    # Configuration File Locations
    # =============================================================

    slam_params_file = os.path.join(
        leo_mapping_dir,
        'config',
        'slam_params.yaml'
    )

    exploration_params_file = os.path.join(
        leo_exploration_dir,
        'config',
        'exploration_params.yaml'
    )

    # =============================================================
    # Launch Configurations
    # =============================================================

    enable_lidar = LaunchConfiguration('enable_lidar')

    enable_mapping = LaunchConfiguration('enable_mapping')

    enable_navigation = LaunchConfiguration('enable_navigation')

    enable_exploration = LaunchConfiguration('enable_exploration')

    nav2_autostart = LaunchConfiguration('nav2_autostart')

    serial_port = LaunchConfiguration('serial_port')

    serial_baudrate = LaunchConfiguration('serial_baudrate')

    laser_frame = LaunchConfiguration('laser_frame')

    # =============================================================
    # Subsystem Launch Arguments
    # =============================================================

    declare_enable_lidar = DeclareLaunchArgument(
        'enable_lidar',
        default_value='true',
        choices=['true', 'false'],
        description='Launch the physical RPLIDAR driver'
    )

    declare_enable_mapping = DeclareLaunchArgument(
        'enable_mapping',
        default_value='true',
        choices=['true', 'false'],
        description='Launch SLAM Toolbox'
    )

    declare_enable_navigation = DeclareLaunchArgument(
        'enable_navigation',
        default_value='true',
        choices=['true', 'false'],
        description='Launch the Nav2 navigation system'
    )

    declare_enable_exploration = DeclareLaunchArgument(
        'enable_exploration',
        default_value='true',
        choices=['true', 'false'],
        description='Launch the frontier exploration node'
    )

    declare_nav2_autostart = DeclareLaunchArgument(
        'nav2_autostart',
        default_value='false',
        choices=['true', 'false'],
        description='Automatically activate Nav2 lifecycle nodes'
    )

    # =============================================================
    # LiDAR Launch Arguments
    # =============================================================

    declare_serial_port = DeclareLaunchArgument(
        'serial_port',
        default_value='/dev/ttyUSB0',
        description='Serial port connected to the RPLIDAR'
    )

    declare_serial_baudrate = DeclareLaunchArgument(
        'serial_baudrate',
        default_value='256000',
        description='RPLIDAR serial communication baud rate'
    )

    declare_laser_frame = DeclareLaunchArgument(
        'laser_frame',
        default_value='laser',
        description='LiDAR coordinate frame'
    )

    # =============================================================
    # Physical LiDAR Driver
    # =============================================================

    lidar = GroupAction(
        scoped=True,
        forwarding=True,
        condition=IfCondition(enable_lidar),

        actions=[
            IncludeLaunchDescription(
                PythonLaunchDescriptionSource(
                    lidar_launch_file
                ),

                launch_arguments={
                    'serial_port': serial_port,
                    'serial_baudrate': serial_baudrate,
                    'frame_id': laser_frame
                }.items()
            )
        ]
    )

    # =============================================================
    # SLAM Toolbox
    # =============================================================

    mapping = GroupAction(
        scoped=True,
        forwarding=True,
        condition=IfCondition(enable_mapping),

        actions=[
            IncludeLaunchDescription(
                PythonLaunchDescriptionSource(
                    mapping_launch_file
                ),

                launch_arguments={
                    'use_sim_time': 'false',
                    'slam_params_file': slam_params_file,
                    'autostart': 'true',
                    'use_lifecycle_manager': 'false'
                }.items()
            )
        ]
    )

    # =============================================================
    # Nav2 Navigation
    # =============================================================

    navigation = GroupAction(
        scoped=True,
        forwarding=True,
        condition=IfCondition(enable_navigation),

        actions=[
            IncludeLaunchDescription(
                PythonLaunchDescriptionSource(
                    navigation_launch_file
                ),

                launch_arguments={
                    'use_sim_time': 'false',
                    'autostart': nav2_autostart
                }.items()
            )
        ]
    )

    # =============================================================
    # Autonomous Frontier Exploration
    # =============================================================

    exploration = GroupAction(
        scoped=True,
        forwarding=True,
        condition=IfCondition(enable_exploration),

        actions=[
            IncludeLaunchDescription(
                PythonLaunchDescriptionSource(
                    exploration_launch_file
                ),

                launch_arguments={
                    'use_sim_time': 'false',
                    'params_file': exploration_params_file
                }.items()
            )
        ]
    )

    # =============================================================
    # Unified Launch Description
    # =============================================================

    return LaunchDescription([

        declare_enable_lidar,
        declare_enable_mapping,
        declare_enable_navigation,
        declare_enable_exploration,

        declare_nav2_autostart,

        declare_serial_port,
        declare_serial_baudrate,
        declare_laser_frame,

        lidar,
        mapping,
        navigation,
        exploration
    ])