import os

from launch_ros.actions import SetRemap
from nav2_common.launch import RewrittenYaml

from ament_index_python.packages import get_package_share_directory

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.actions import IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration


def generate_launch_description():

    # ==========================================================
    # Locate the Leo navigation package
    # ==========================================================
    leo_navigation_dir = get_package_share_directory(
        'leo_navigation'
    )

    # ==========================================================
    # Locate the installed Nav2 bringup package
    # ==========================================================
    nav2_bringup_dir = get_package_share_directory(
        'nav2_bringup'
    )

    # ==========================================================
    # Locate our customised Nav2 configuration file
    # ==========================================================
    nav2_params_file = os.path.join(
        leo_navigation_dir,
        'config',
        'nav2_params.yaml'
    )

    # ==========================================================
    # Locate the original Nav2 navigation launch file
    # ==========================================================
    nav2_launch_file = os.path.join(
        nav2_bringup_dir,
        'launch',
        'navigation_launch.py'
    )

    # ==========================================================
    # Launch configurations
    # ==========================================================
    use_sim_time = LaunchConfiguration('use_sim_time')
    autostart = LaunchConfiguration('autostart')

    # ==========================================================
    # Declare simulation time argument
    # ==========================================================
    declare_use_sim_time = DeclareLaunchArgument(
        'use_sim_time',
        default_value='false',
        choices=['true', 'false'],
        description='Use simulation time instead of system time'
    )

    # ==========================================================
    # Declare automatic startup argument
    # ==========================================================
    declare_autostart = DeclareLaunchArgument(
        'autostart',
        default_value='false',
        choices=['true', 'false'],
        description='Activate Nav2 only after commissioning checks'
    )

    # ==========================================================
    # Route docking velocity commands through the navigation pipeline
    # ==========================================================
    docking_velocity_remap = SetRemap(
        src='docking_server:cmd_vel',
        dst='cmd_vel_nav'
    )

    # ==========================================================
    # Resolve the installed forward-only behavior tree
    # ==========================================================
    behavior_tree = os.path.join(
        leo_navigation_dir, 'config', 'navigate_forward_only.xml'
    )
    configured_params = RewrittenYaml(
        source_file=nav2_params_file,
        root_key='',
        param_rewrites={'default_nav_to_pose_bt_xml': behavior_tree},
        convert_types=True,
    )

    # ==========================================================
    # Include the existing Nav2 navigation launch file
    # ==========================================================
    navigation = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(nav2_launch_file),
        launch_arguments={
            'namespace': '',
            'use_sim_time': use_sim_time,
            'autostart': autostart,
            'params_file': configured_params,
            'use_composition': 'False',
            'use_respawn': 'False',
            'log_level': 'info'
        }.items()
    )

    # ==========================================================
    # Return the complete launch description
    # ==========================================================
    return LaunchDescription([
        declare_use_sim_time,
        declare_autostart,
        docking_velocity_remap,
        navigation
    ])