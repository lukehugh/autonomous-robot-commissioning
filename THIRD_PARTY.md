# Third-party notices

ARC's own code is under the [MIT license](LICENSE). Upstream assets and libraries retain their licenses.

## Robot model

The simulation uses the Franka Emika Panda from [MuJoCo Menagerie](https://github.com/google-deepmind/mujoco_menagerie/tree/0b8773ab17a2472e819ac366cd9f73d4df352435/franka_emika_panda), revision `0b8773ab17a2472e819ac366cd9f73d4df352435`. The adapted MJCF, collision meshes and compressed viewer meshes are distributed under [Apache License 2.0](src/arc/playground/equipment/LICENSE). The [asset notice](src/arc/playground/equipment/NOTICE.md) describes the changes. The same files are included in the Python package under `arc/playground/equipment`.

## Browser assets

The prebuilt viewer and the example HTML include these components. The viewer embeds the full license text and copyright notices in each document. Open **About → Open source notices** to read them. The README preview and social preview use scenes rendered with that viewer.

| Component | Copyright | License |
| --- | --- | --- |
| [Three.js r180](https://github.com/mrdoob/three.js/tree/r180), including OrbitControls | © 2010–2025 three.js authors | [MIT](https://github.com/mrdoob/three.js/blob/r180/LICENSE) |
| [Manrope](https://github.com/sharanda/manrope), via @fontsource-variable/manrope 5.2.8 | © 2019 The Manrope Project Authors | SIL Open Font License 1.1 |
| [IBM Plex Mono](https://github.com/IBM/plex), via @fontsource/ibm-plex-mono 5.2.7 | © 2017 IBM Corp. All rights reserved. | SIL Open Font License 1.1 |

The [viewer lockfile](viewer/package-lock.json) pins the build inputs. See [build.mjs](viewer/build.mjs) for the inclusion of the upstream license files.

## Installed dependencies

The simulator uses [MuJoCo](https://github.com/google-deepmind/mujoco) and other packages pinned in [uv.lock](uv.lock). The optional participant images install the MIT-licensed [Pi coding agent](https://www.npmjs.com/package/@earendil-works/pi-coding-agent/v/1.11.0) and the dependencies in its [lockfile](containers/pi/package-lock.json). These packages are installed separately when preparing a workspace or building images. Keep their notices and those of the base images when redistributing a built environment.
