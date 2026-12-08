import os

from ament_index_python.packages import get_package_share_directory

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.actions import IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration


def generate_launch_description():

    # Locate the required ROS 2 packages
    mapping_package = get_package_share_directory('leo_mapping')

    slam_package = get_package_share_directory('slam_toolbox')

    # Locate our SLAM configuration file
    slam_params_file = os.path.join(
        mapping_package,
        'config',
        'slam_params.yaml'
    )

    # Declare the simulation time argument
    use_sim_time = DeclareLaunchArgument(
        'use_sim_time',
        default_value='true',
        description='Use simulation clock'
    )

    # Launch SLAM Toolbox in asynchronous mapping mode
    slam_toolbox = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(
                slam_package,
                'launch',
                'online_async_launch.py'
            )
        ),
        launch_arguments={
            'use_sim_time': LaunchConfiguration('use_sim_time'),
            'slam_params_file': slam_params_file
        }.items()
    )

    return LaunchDescription([
        use_sim_time,
        slam_toolbox
    ])