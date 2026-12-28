#pragma once
// Opt-in, read-only game-thread telemetry. Commands: scalingsurvey once|start|stop [label].
#include <string>

namespace nbl::lab::scaling_survey {
void Init(const std::wstring& root);
void Command(const std::string& action, const std::string& label);
void Tick(float dt);
}
