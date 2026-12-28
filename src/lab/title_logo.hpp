#pragma once
// Title screen: a brown, crooked "POOP" stuck over the NIGHT of the logo, so that it reads POOPREIGN DAYBREAK.
#include <string>

namespace nbl::lab::title_logo {

void Tick(float dt);                  // game thread: looks for the title only while there is no player
void Draw(const std::wstring& root);  // render thread (overlay draw callback); picture: data/codex/title_poop.etdi

}  // namespace nbl::lab::title_logo
