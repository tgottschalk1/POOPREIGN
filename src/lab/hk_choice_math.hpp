#pragma once

namespace nbl::lab::hollow_knight {

// Mirror the source Can Throw? FSM: Hornet can throw when she is beyond the
// right threshold and the hero is left of her, or beyond the left threshold
// and the hero is right of her. The caller supplies plane-relative metres.
inline bool HornetUsesChoiceB(float hornetAlong, float heroRelative,
                              float leftThreshold, float rightThreshold) {
    const bool heroRight = heroRelative >= 0;
    const bool canThrow = (hornetAlong > rightThreshold && !heroRight) ||
                          (hornetAlong < leftThreshold && heroRight);
    return !canThrow;
}

// Watcher Knights' Set Time state enters In Range Double when more than the
// configured number of other Knights are active. livingActors includes self.
inline bool WatcherUsesDoubleBranch(int livingActors, int otherKnightThreshold) {
    return livingActors > 0 && livingActors - 1 > otherKnightThreshold;
}

}  // namespace nbl::lab::hollow_knight
