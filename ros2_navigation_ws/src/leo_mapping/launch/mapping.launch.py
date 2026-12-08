import os

from ament_index_python.packages import get_package_share_directory

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.actions import IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration


def generate_launch_description() -> LaunchDescription:

    # ==========================================================
    # Package directories
    # ==========================================================

    mapping_package = get_package_share_directory(
        'leo_mapping'
    )

    slam_toolbox_package = get_package_share_directory(
        'slam_toolbox'
    )

    # ==========================================================
    # Configuration and launch file paths
    # ==========================================================

    default_params_file = os.path.join(
        mapping_package,
        'config',
        'slam_params.yaml'
    )

    slam_launch_file = os.path.join(
        slam_toolbox_package,
        'launch',
        'online_async_launch.py'
    )

    # ==========================================================
    # Configurable launch arguments
    # ==========================================================

    use_sim_time = LaunchConfiguration('use_sim_time')

    slam_params_file = LaunchConfiguration('slam_params_file')

    launch_arguments = [

        DeclareLaunchArgument(
            'use_sim_time',
            default_value='false',
            choices=['true', 'false'],
            description='Use simulation time instead of system time'
        ),

        DeclareLaunchArgument(
            'slam_params_file',
            default_value=default_params_file,
            description='Path to the SLAM Toolbox configuration file'
        ),

    ]

    # ==========================================================
    # Online asynchronous SLAM Toolbox
    # ==========================================================

    slam_toolbox_launch = IncludeLaunchDescription(

        PythonLaunchDescriptionSource(
            slam_launch_file
        ),

        launch_arguments={

            'use_sim_time': use_sim_time,

            'slam_params_file': slam_params_file,

        }.items(),

    )

    # ==========================================================
    # Launch description
    # ==========================================================

    return LaunchDescription(
        launch_arguments + [
            slam_toolbox_launch,
        ]
    )