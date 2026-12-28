#pragma once
#include <string>

namespace nbl::poopreign::clock {
struct View {
    bool available = false, skipping = false;
    int hour = -1, minute = -1, circle = -1;
    float speed = 1;
    std::string status;
};
void SetSpeed(float speed);
bool SkipToNight();
void Tick(float dt, bool daytime, bool enabled);
View Snapshot();
// Native play-area clock, not the visual time of day. Used to distinguish
// preloaded/day-event bosses from the actual closing-circle encounter.
bool NightWindow();
}  // namespace nbl::poopreign::clock
