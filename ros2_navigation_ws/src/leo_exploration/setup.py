import os
from glob import glob
from setuptools import find_packages, setup

package_name = 'leo_exploration'

# =============================================================
# Package configuration
# =============================================================

setup(
    name=package_name,
    version='0.0.0',

    packages=find_packages(exclude=['test']),

    data_files=[
        (
            'share/ament_index/resource_index/packages',
            ['resource/' + package_name]
        ),
        (
            'share/' + package_name,
            ['package.xml']
        ),
        (
            os.path.join('share', package_name, 'config'),
            glob('config/*.yaml')
        ),
        (
            os.path.join('share', package_name, 'launch'),
            glob('launch/*.launch.py')
        ),
    ],

    install_requires=['setuptools'],
    zip_safe=True,

    maintainer='student',
    maintainer_email='student@example.com',

    description=(
        'Autonomous frontier-based exploration for the Leo Rover'
    ),

    license='TODO: License declaration',

    tests_require=['pytest'],

    # =========================================================
    # ROS 2 executable registration
    # =========================================================

    entry_points={
        'console_scripts': [
            'frontier_exploration_node = '
            'leo_exploration.frontier_exploration_node:main',
        ],
    },
)