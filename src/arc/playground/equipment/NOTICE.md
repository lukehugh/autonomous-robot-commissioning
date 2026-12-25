# Panda assets

Source [MuJoCo Menagerie, Franka Emika Panda](https://github.com/google-deepmind/mujoco_menagerie/tree/0b8773ab17a2472e819ac366cd9f73d4df352435/franka_emika_panda). The pinned upstream README documents the original conversion from the Franka URDF. See REVISION and LICENSE (Apache 2.0).

ARC retains the arm kinematics, inertia, limits and collision meshes. The default pose was moved to standby by rebasing the joint reference frames. The simulation uses the lightweight collision meshes for camera rendering, independent position drives, box fingers, frictional pads and a tool site. It omits the original tendon and finger coupling. These controller and contact parameters are experimental approximations.

The bundled browser viewer also uses the original arm and hand visual meshes, welded, smoothed, quantized and compressed for ARC. Its fingers show the actual ARC pad geometry. The conversion script is viewer/panda.py.
