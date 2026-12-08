import os
from glob import glob

from setuptools import find_packages, setup

package_name = 'leo_real_description'

# ==========================================================
# Package configuration
# ==========================================================

setup(
    name=package_name,
    version='0.0.0',

    packages=find_packages(exclude=['test']),

    # ======================================================
    # Install package resources and robot description
    # ======================================================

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
            os.path.join('share', package_name, 'urdf'),
            glob('urdf/*.xacro')
        ),
    ],

    install_requires=['setuptools'],
    zip_safe=True,

    maintainer='Han Zhang',
    maintainer_email='',

    description='Physical LiDAR description for Leo Rover',
    license='TODO: License declaration',

    tests_require=['pytest'],

    entry_points={
        'console_scripts': [],
    },
)