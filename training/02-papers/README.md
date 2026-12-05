# Papers

arXiv papers are downloaded to [`pdf/`](pdf/) (local only, not in git); journal papers are listed by DOI, download them on a university or company network.

Entry template (copy to the end when adding one):

```
### Short name: Full title
- Authors, venue, year:
- Link: (arXiv or DOI)
- Local PDF: pdf/<arXiv id>-<short name>.pdf (optional)
- Why read it: one sentence, and which part of our work it relates to
- Phase: 0 / 1 / 2 / 3 / 4 / 5 / later
- Added: YYYY-MM-DD
```

---

## Two approaches to embodied agents

### SayCan: Do As I Can, Not As I Say: Grounding Language in Robotic Affordances
- Authors, venue, year: Ahn et al. (Google), 2022
- Link: https://arxiv.org/abs/2204.01691
- Local PDF: `pdf/2204.01691-SayCan.pdf`
- Why read it: a language model picks the next step from a set of pretrained skills, with an affordance score constraining the choice. Our runtime approach, where the model can only choose whitelisted skills, is of this kind.
- Phase: 0 (optional)

### Code as Policies: Language Model Programs for Embodied Control
- Authors, venue, year: Liang et al. (Google), 2022
- Link: https://arxiv.org/abs/2209.07753
- Local PDF: `pdf/2209.07753-Code-as-Policies.pdf`
- Why read it: a language model writes programs that call perception and control APIs directly. The "agent writes the control program" idea in Google's Antigravity plugin comes from this line of work.
- Phase: 0 (optional)

### Gemini Robotics: Bringing AI into the Physical World
- Authors, venue, year: Gemini Robotics Team (Google DeepMind), 2025
- Link: https://arxiv.org/abs/2503.20020
- Local PDF: `pdf/2503.20020-Gemini-Robotics.pdf`
- Why read it: the model capabilities behind Google's approach, especially spatial understanding (pointing at objects in an image, estimating 3D positions), which bears directly on phase 2 object localization.
- Phase: 0 (optional), 2

## Perception and calibration

### Zhang 2000: A Flexible New Technique for Camera Calibration
- Authors, venue, year: Zhengyou Zhang, IEEE Transactions on Pattern Analysis and Machine Intelligence, 2000
- Link: https://doi.org/10.1109/34.888718
- Why read it: the standard method for camera intrinsics from checkerboard photos at several angles; OpenCV's `calibrateCamera` implements it.
- Phase: 1

### Tsai & Lenz 1989: A New Technique for Fully Autonomous and Efficient 3D Robotics Hand/Eye Calibration
- Authors, venue, year: R. Y. Tsai, R. K. Lenz, IEEE Transactions on Robotics and Automation, 1989
- Link: https://doi.org/10.1109/70.34770
- Why read it: the classic hand-eye calibration solution and the default method of OpenCV's `calibrateHandEye`. Once AX = XB makes sense, calibrating the overhead camera (eye-to-hand) and the wrist camera (eye-in-hand) become clearly distinct problems.
- Phase: 1

### Chaumette & Hutchinson 2006: Visual Servo Control, Part I: Basic Approaches
- Authors, venue, year: F. Chaumette, S. Hutchinson, IEEE Robotics & Automation Magazine, 2006
- Link: https://doi.org/10.1109/MRA.2006.250573
- Why read it: an introductory tutorial on image-based visual servoing (IBVS). The `visual-servoing` skill in Google's plugin uses IBVS; it corresponds to P2 fine alignment on our roadmap.
- Phase: later

## Imitation learning and vision-language-action models

### ACT: Learning Fine-Grained Bimanual Manipulation with Low-Cost Hardware
- Authors, venue, year: Tony Z. Zhao, Vikash Kumar, Sergey Levine, Chelsea Finn, RSS 2023
- Link: https://arxiv.org/abs/2304.13705
- Local PDF: `pdf/2304.13705-ACT-bimanual-low-cost.pdf`
- Why read it: Action Chunking with Transformers. dorobot-studio's "collect → train → closed-loop inference" pipeline uses ACT.
- Phase: 5

### SmolVLA: A Vision-Language-Action Model for Affordable and Efficient Robotics
- Authors, venue, year: Hugging Face LeRobot team, 2025
- Link: https://arxiv.org/abs/2506.01844
- Local PDF: `pdf/2506.01844-SmolVLA.pdf`
- Why read it: a small vision-language-action model aimed at low-cost arms like the SO-100/101. AISLE has a SmolVLA evaluation graph on the SO-101.
- Phase: 5 (optional)
