# ros2_navigation_ws — Leo Rover physical LiDAR navigation

This workspace prepares the physical Leo Rover for online mapping and autonomous frontier exploration using an RPLIDAR A2-M12, ROS 2 Jazzy, SLAM Toolbox and Nav2. No pre-built map is required. The initial operating environment is assumed to contain static obstacles.

**Status: offline build validated on Ubuntu 24.04 / ROS 2 Jazzy. Physical integration and commissioning are pending. Do not enable autonomous motion yet.**

## System architecture

```text
Physical Leo Rover / Intel NUC
 RPLIDAR ── /scan ──┬── SLAM Toolbox ── /map ──┐
 Rover odometry ────┴── TF                    │
                         Python frontier exploration
                                      │ navigation goals
                                      v
                         Nav2 planner and controller
                                      │ /cmd_vel_nav
                              Velocity smoother
                                      │ /cmd_vel_smoothed
                              Collision monitor
                                      │ /cmd_vel_commissioning
                                      X Motor connection pending
 Laptop: remote RViz2 via ROS 2 network
```

The existing rover hardware controller must supply odometry and accept the eventual commissioned motor command interface. The NUC is intended to run the navigation stack; the laptop is intended to run RViz2. Neither hardware interface nor network topology has yet been verified.

| Package | Responsibility |
|---|---|
| `rplidar_ros` | Physical LiDAR driver |
| `leo_real_description` | Physical LiDAR mounting Xacro macro |
| `leo_real_bringup` | Python LiDAR and unified bringup launch files |
| `leo_mapping` | Online asynchronous SLAM Toolbox |
| `leo_navigation` | Nav2 planning, control, smoothing and collision monitoring |
| `leo_exploration` | Python frontier detection, clustering, goal selection, watchdogs and termination |

## Interfaces

These are the intended ROS interfaces; verify actual rover names, types and publishers before connecting motors.

| Topic | Type | Purpose |
|---|---|---|
| `/scan` | `sensor_msgs/msg/LaserScan` | Physical LiDAR measurements |
| `/odom` | `nav_msgs/msg/Odometry` | Rover odometry |
| `/tf`, `/tf_static` | `tf2_msgs/msg/TFMessage` | Coordinate transforms |
| `/robot_description` | `std_msgs/msg/String` | Robot description |
| `/map` | `nav_msgs/msg/OccupancyGrid` | Online map |
| `/global_costmap/costmap` | `nav_msgs/msg/OccupancyGrid` | Global navigation costs |
| `/local_costmap/costmap` | `nav_msgs/msg/OccupancyGrid` | Local navigation costs |
| `/plan` | `nav_msgs/msg/Path` | Planned path |
| `/cmd_vel_nav` | `geometry_msgs/msg/Twist` | Navigation velocity |
| `/cmd_vel_smoothed` | `geometry_msgs/msg/Twist` | Smoothed velocity |
| `/cmd_vel_commissioning` | `geometry_msgs/msg/Twist` | Collision-monitored output, intentionally not connected to motors |
| `/leo/exploration_markers` | `visualization_msgs/msg/MarkerArray` | Frontiers and exploration status |

| Action / parameter | Purpose |
|---|---|
| `/compute_path_to_pose` (`nav2_msgs/action/ComputePathToPose`) | Check reachability |
| `/navigate_to_pose` (`nav2_msgs/action/NavigateToPose`) | Execute navigation goals |
| `/frontier_exploration_node: exploration_enabled` | Enable/disable exploration; disabled at startup |

Expected TF chain: `map → odom → base_footprint → base_link → laser`. SLAM supplies `map → odom`; existing rover software must provide odometry and robot geometry. The LiDAR macro is not a complete URDF and does not publish TF on its own. Integrate it into the actual robot description after measuring the mount; avoid duplicate TF publishers.

## Prerequisites

Target platform: Ubuntu 24.04 LTS and ROS 2 Jazzy. Confirm NUC compatibility first. Install ROS 2 using the official Jazzy installation instructions if needed. The following commands assume the ROS apt repository is configured. Install only missing groups.

### Build tools

```bash
sudo apt update
sudo apt install git python3-colcon-common-extensions python3-rosdep
```

### Robot description and launch tools

```bash
sudo apt install ros-jazzy-xacro ros-jazzy-robot-state-publisher ros-jazzy-launch-ros
```

### Mapping and navigation

```bash
sudo apt install ros-jazzy-slam-toolbox ros-jazzy-navigation2 ros-jazzy-nav2-bringup
```

### Visualisation (laptop)

```bash
sudo apt install ros-jazzy-rviz2
```

The RPLIDAR driver is included in source. Existing Leo Rover hardware software is a separate prerequisite whose installation depends on the actual rover configuration. Gazebo and simulation bridges are not required.

## Workspace structure

```text
ros2_navigation_ws/
├── README.md
├── .gitignore
├── rviz/leo_exploration.rviz
└── src/
    ├── rplidar_ros/
    ├── leo_real_description/urdf/rplidar.xacro
    ├── leo_real_bringup/launch/
    │   ├── lidar.launch.py
    │   └── physical_bringup.launch.py
    ├── leo_mapping/
    │   ├── config/slam_params.yaml
    │   └── launch/mapping.launch.py
    ├── leo_navigation/
    │   ├── config/nav2_params.yaml
    │   ├── config/navigate_forward_only.xml
    │   └── launch/navigation.launch.py
    └── leo_exploration/
        ├── config/exploration_params.yaml
        ├── launch/exploration.launch.py
        └── leo_exploration/frontier_exploration_node.py
```

## Build and install

Copy or clone the source workspace into `~/ros2_navigation_ws`. The team repository URL and subdirectory are not yet specified. Transfer source, README, `.gitignore` and the active RViz configuration only; exclude `build/`, `install/`, `log/`, backups and recordings. `.gitignore` does not filter ordinary file copies. Check whether the copied RPLIDAR repository contains nested Git metadata before committing; preserve upstream licensing and use an intentional vendoring or submodule strategy.

Use a clean shell without older workspace overlays:

```bash
env -i HOME="$HOME" USER="$USER" TERM="$TERM" PATH="/usr/local/bin:/usr/bin:/bin" bash --noprofile --norc
source /opt/ros/jazzy/setup.bash
cd ~/ros2_navigation_ws
```

If rosdep has never been initialised, run `sudo rosdep init` once. Then:

```bash
rosdep update
rosdep install --from-paths src --ignore-src --rosdistro jazzy -r -y
colcon build --symlink-install
source install/setup.bash
```

Expected: six packages build successfully. Existing RPLIDAR SDK compiler warnings were observed during the laptop build; no build failure occurred.

### Offline validation

```bash
for pkg in leo_real_description leo_real_bringup leo_mapping leo_navigation leo_exploration rplidar_ros; do
    ros2 pkg prefix "$pkg"
done
ros2 pkg executables leo_exploration
ros2 pkg executables rplidar_ros
ros2 launch leo_real_bringup physical_bringup.launch.py --show-args
```

All prefixes should refer to the new workspace. Required executables are `frontier_exploration_node` and `rplidar_node`. The argument inspection does not start nodes or verify runtime parameters.

## Hardware deployment and commissioning (pending)

Do not execute the following operational commands until the corresponding hardware checks are complete.

1. Inspect NUC OS, ROS distribution, rover controller, existing TF and motor interfaces.
2. Establish ROS network communication and synchronise clocks. Use matching ROS domain IDs and compatible discovery settings; do not use LOCALHOST-only discovery across machines.
3. Transfer and build source on the NUC. Source the correct workspace on every terminal.
4. Verify independent emergency stop, motor command timeout, exclusive command routing and a controlled test area before powered motion.
5. Confirm the LiDAR serial device and permissions. Prefer a verified stable device path under `/dev/serial/by-id/` if available. Do not make the serial device world-writable.
6. Verify scan data, mounting transform, odometry, TF and measured robot footprint. Keep motor commands disconnected during sensor and navigation configuration checks.
7. Commission supervised motion, mapping, Nav2 and collision monitoring in stages. Connect the motor output only after the interface and independent stop mechanisms have been verified.
8. Test autonomous exploration last, with a supervisor ready to stop the rover.

### LiDAR-only test (after hardware inspection)

```bash
ros2 launch leo_real_bringup lidar.launch.py serial_port:=/dev/ttyUSB0
```

Initial driver settings: 256000 baud, `laser` frame, Standard scan mode, angular compensation enabled, non-inverted. Verify actual device, orientation and scan mode. The sensor was previously tested separately at approximately 12 Hz; the integrated system has not been tested.

```bash
ros2 topic info /scan
ros2 topic hz /scan
```

### Unified bringup (stationary commissioning only)

Once the rover hardware interfaces and sensor checks are ready, and motor actuation is independently inhibited:

```bash
ros2 launch leo_real_bringup physical_bringup.launch.py nav2_autostart:=false
```

The unified launch starts LiDAR, SLAM, Nav2 and exploration by default. Each subsystem has a separate launch scope and can be disabled using `enable_lidar`, `enable_mapping`, `enable_navigation` or `enable_exploration`. Do not start duplicate drivers or TF publishers. SLAM autostarts; Nav2 does not; exploration starts disabled. Runtime scope isolation and loaded parameters still need verification. The unified launch does not launch the existing rover motor driver or publish its robot description.

### Remote RViz2 (laptop)

After network setup, source ROS 2 and the appropriate local workspace and run:

```bash
rviz2 -d ~/ros2_navigation_ws/rviz/leo_exploration.rviz --ros-args -p use_sim_time:=false
```

The default fixed frame is `map`. For initial LiDAR-only testing, use `laser` until the map and TF chain are available.

### Navigation and exploration controls

The initial physical Nav2 settings target a maximum forward speed of 0.10 m/s and angular speed of 0.30 rad/s, with forward-only navigation and no reverse recovery in the configured navigation behaviour tree. These are provisional settings, not verified physical safety limits. The collision monitor output remains `/cmd_vel_commissioning`. Verify actual runtime parameters and command routing before any motor connection.

After all commissioning checks, activate Nav2 through its lifecycle manager using the verified service interface. Only after supervised navigation succeeds should exploration be enabled:

```bash
ros2 param set /frontier_exploration_node exploration_enabled true
```

To request exploration stop:

```bash
ros2 param set /frontier_exploration_node exploration_enabled false
```

Confirm navigation cancellation and actual rover standstill. Use the independent emergency stop if motion is unexpected or cancellation fails. Disabling exploration or pressing Ctrl+C is not a guaranteed motor stop. Shut down exploration, navigation, mapping and LiDAR after the rover is safely stationary and motor actuation is inhibited.

## Troubleshooting and limitations

| Symptom | Check |
|---|---|
| Package not found | Source ROS and the new workspace, check package prefixes |
| Serial device unavailable | Confirm USB connection, device path and appropriate group permissions |
| No remote topics | Check network, ROS domain, discovery and clock synchronisation |
| No map or TF errors | Check scan timestamps, odometry and complete TF chain |
| Wrong parameters | Inspect runtime node parameters; `--show-args` alone is insufficient |
| Exploration remains waiting | Verify Nav2 lifecycle state, map, costmaps, scan and TF freshness |
| No motor motion | Expected during commissioning; do not bypass the disconnected output |

Physical mounting, footprint, sensor coverage, stopping distance, odometry, network latency, runtime parameter compatibility and autonomous navigation performance remain unverified. Collision Monitor and the Python watchdog are software safeguards, not certified emergency stop systems. Frontier completion is not proof of complete coverage. Dynamic obstacles and uneven terrain have not been validated. Update this README after physical commissioning with measured results and the actual deployment procedure.
