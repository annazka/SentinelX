// The X. One arm per service: its outline, the direction it breaks away, and the middle of the cut.
const MARK = {
  beam: [[24, 32], [96, 32], [232, 224]],
  arms: {
    web: { points: [[24, 32], [96, 32], [174.3, 142.6], [157.1, 154.9]], out: [-0.578, 0.816], cut: [165.7, 148.7], inBeam: true },
    auth: { points: [[232, 32], [173, 115.3], [160.6, 97.9]], out: [0.808, 0.589], cut: [167, 106.6] },
    payments: { points: [[24, 224], [96, 224], [141, 160.4], [117, 138.2]], out: [-0.678, -0.735], cut: [129, 149.3] },
    db: { points: [[174.3, 142.6], [232, 224], [157.1, 154.9]], out: [0.578, -0.816], cut: [165.7, 148.7], inBeam: true },
  },
};
