import os

from ament_index_python.packages import get_package_share_directory

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration

from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():

    # =============================================================
    # Package and Configuration Paths
    # =============================================================

    leo_exploration_dir = get_package_share_directory(
        'leo_exploration'
    )

    default_params_file = os.path.join(
        leo_exploration_dir,
        'config',
        'exploration_params.yaml'
    )

    # =============================================================
    # Launch Configurations
    # =============================================================

    use_sim_time = LaunchConfiguration('use_sim_time')

    params_file = LaunchConfiguration('params_file')

    # =============================================================
    # Launch Arguments
    # =============================================================

    declare_use_sim_time = DeclareLaunchArgument(
        'use_sim_time',
        default_value='false',
        choices=['true', 'false'],
        description='Use simulation time instead of system time'
    )

    declare_params_file = DeclareLaunchArgument(
        'params_file',
        default_value=default_params_file,
        description='Path to the exploration configuration file'
    )

    # =============================================================
    # Frontier Exploration Node
    # =============================================================

    frontier_exploration_node = Node(
        package='leo_exploration',
        executable='frontier_exploration_node',
        name='frontier_exploration_node',

        output='screen',
        emulate_tty=True,
        respawn=False,

        parameters=[
            params_file,
            {
                'use_sim_time': ParameterValue(
                    use_sim_time,
                    value_type=bool
                ),

                'exploration_enabled': False
            }
        ]
    )

    # =============================================================
    # Launch Description
    # =============================================================

    return LaunchDescription([
        declare_use_sim_time,
        declare_params_file,
        frontier_exploration_node
    ])