#pragma once
// The endless run in the running game (Daybreak addon; data/poopreign/roguelike.json "loop"."enabled"): follows the
// expedition's own event flags, carries the character (loop_carry), offers only the loop's secret Nightlord, keeps
// loops 2+ on Limveld and strengthens enemies. Called from poopreign::game only.
#include <string>

namespace nbl::poopreign::loop {
struct View {
    bool enabled = false, inHold = false, won = false, inExpedition = false;
    int loop = 1;
    unsigned long long seed = 0;
    double seconds = 0, coefficient = 1;
    std::string status, notice;  // notice: large text for a few seconds
};
void Init(const std::wstring& root);
void Tick(float dt);     // game thread
bool Enabled();
void RequestEnd();       // any thread: end the run (after a win or in the Hold)
View Snapshot();         // any thread
}  // namespace nbl::poopreign::loop
