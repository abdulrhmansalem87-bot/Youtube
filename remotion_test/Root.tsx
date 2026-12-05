import { Composition } from "remotion";
import { Lane4Motion, LANE4_FRAMES, FPS, W, H } from "./Lane4Motion";
export const RemotionRoot = () => (
  <>
    <Composition
      id="Lane4Motion"
      component={Lane4Motion}
      durationInFrames={LANE4_FRAMES}
      fps={FPS}
      width={W}
      height={H}
    />
  </>
);
