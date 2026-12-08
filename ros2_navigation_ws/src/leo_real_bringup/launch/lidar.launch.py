from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration

from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description() -> LaunchDescription:

    # ==========================================================
    # Configurable LiDAR parameters
    # ==========================================================

    serial_port = LaunchConfiguration('serial_port')
    serial_baudrate = LaunchConfiguration('serial_baudrate')
    frame_id = LaunchConfiguration('frame_id')
    inverted = LaunchConfiguration('inverted')
    angle_compensate = LaunchConfiguration('angle_compensate')
    scan_mode = LaunchConfiguration('scan_mode')

    # ==========================================================
    # Launch argument declarations
    # ==========================================================

    launch_arguments = [

        DeclareLaunchArgument(
            'serial_port',
            default_value='/dev/ttyUSB0',
            description='Serial port of the physical RPLIDAR'
        ),

        DeclareLaunchArgument(
            'serial_baudrate',
            default_value='256000',
            description='Serial baud rate of the RPLIDAR A2-M12'
        ),

        DeclareLaunchArgument(
            'frame_id',
            default_value='laser',
            description='LiDAR coordinate frame'
        ),

        DeclareLaunchArgument(
            'inverted',
            default_value='false',
            description='Whether the LiDAR is mounted inverted'
        ),

        DeclareLaunchArgument(
            'angle_compensate',
            default_value='true',
            description='Enable angular compensation'
        ),

        DeclareLaunchArgument(
            'scan_mode',
            default_value='Standard',
            description='RPLIDAR scanning mode'
        ),

    ]

    # ==========================================================
    # Physical RPLIDAR driver
    # ==========================================================

    lidar_node = Node(

        package='rplidar_ros',
        executable='rplidar_node',
        name='rplidar_node',

        output='screen',
        emulate_tty=True,

        parameters=[{

            'use_sim_time': False,

            'channel_type': 'serial',

            'serial_port': ParameterValue(
                serial_port,
                value_type=str
            ),

            'serial_baudrate': ParameterValue(
                serial_baudrate,
                value_type=int
            ),

            'frame_id': ParameterValue(
                frame_id,
                value_type=str
            ),

            'inverted': ParameterValue(
                inverted,
                value_type=bool
            ),

            'angle_compensate': ParameterValue(
                angle_compensate,
                value_type=bool
            ),

            'scan_mode': ParameterValue(
                scan_mode,
                value_type=str
            ),

        }],

    )

    # ==========================================================
    # Launch description
    # ==========================================================

    return LaunchDescription(
        launch_arguments + [
            lidar_node,
        ]
    )