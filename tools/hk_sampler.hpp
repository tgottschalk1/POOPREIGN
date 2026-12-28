// Sampling profiler for HkSim --profile: a second thread stops the simulation thread every ~0.5 ms while a step runs and
// records its call stack. Report: inclusive and exclusive shares, for all steps and for the slow ones alone.
#pragma once
#include <windows.h>
#include <dbghelp.h>
#include <algorithm>
#include <atomic>
#include <cstdio>
#include <map>
#include <set>
#include <string>
#include <thread>
#include <vector>
#pragma comment(lib, "dbghelp.lib")
class Sampler {
    struct Sample { int step; std::vector<DWORD64> at; };
    HANDLE target_ = nullptr;
    std::vector<Sample> samples_;
    std::atomic<int> step_{-1};
    std::atomic<bool> stop_{false};
    std::thread thread_;
    void Take(int step) {
        DWORD64 frames[48]; int n = 0;
        if (SuspendThread(target_) == DWORD(-1)) return;
        CONTEXT c{}; c.ContextFlags = CONTEXT_FULL;
        if (GetThreadContext(target_, &c)) {
            // No allocation and no symbol lookup while the thread is stopped: it may hold the heap lock.
            while (n < 48 && c.Rip) {
                frames[n++] = c.Rip;
                DWORD64 base = 0;
                if (auto* fn = RtlLookupFunctionEntry(c.Rip, &base, nullptr)) {
                    void* handler = nullptr; DWORD64 establisher = 0;
                    RtlVirtualUnwind(UNW_FLAG_NHANDLER, base, c.Rip, fn, &c, &handler, &establisher, nullptr);
                } else { c.Rip = *reinterpret_cast<DWORD64*>(c.Rsp); c.Rsp += 8; }
            }
        }
        ResumeThread(target_);
        samples_.push_back({step, {frames, frames + n}});
    }
public:
    void Start() {
        DuplicateHandle(GetCurrentProcess(), GetCurrentThread(), GetCurrentProcess(), &target_, 0, FALSE, DUPLICATE_SAME_ACCESS);
        thread_ = std::thread([this] {
            while (!stop_) { if (const int s = step_; s >= 0) Take(s); Sleep(0); for (volatile int i = 0; i < 60000; i++) {} }
        });
    }
    void Begin(int step) { step_ = step; }
    void End() { step_ = -1; }
    void Report(const std::vector<double>& stepMs, double slow) {
        stop_ = true; thread_.join();
        const HANDLE p = GetCurrentProcess();
        SymSetOptions(SYMOPT_UNDNAME | SYMOPT_DEFERRED_LOADS);
        SymInitialize(p, nullptr, TRUE);
        std::map<DWORD64, std::string> names;
        const auto name = [&](DWORD64 a) -> const std::string& {
            auto& s = names[a];
            if (s.empty()) {
                alignas(SYMBOL_INFO) char buffer[sizeof(SYMBOL_INFO) + 512]; auto* info = reinterpret_cast<SYMBOL_INFO*>(buffer);
                info->SizeOfStruct = sizeof(SYMBOL_INFO); info->MaxNameLen = 500; DWORD64 off = 0;
                s = SymFromAddr(p, a, &off, info) ? std::string(info->Name, info->NameLen).substr(0, 110) : "?";
            }
            return s;
        };
        for (int pass = 0; pass < 2; pass++) {
            std::map<std::string, int> in, out; int total = 0;
            for (const auto& s : samples_) {
                if (pass && (s.step >= int(stepMs.size()) || stepMs[size_t(s.step)] < slow)) continue;
                total++;
                std::set<std::string> seen;
                for (size_t i = 0; i < s.at.size(); i++) { const auto& n = name(s.at[i]); if (!i) out[n]++; if (seen.insert(n).second) in[n]++; }
            }
            if (!total) continue;
            std::printf("--- %s: %d samples\n", pass ? "slow steps" : "all steps", total);
            for (int k = 0; k < 2; k++) {
                std::vector<std::pair<int, std::string>> v; for (auto& [n, c] : k ? out : in) v.push_back({c, n});
                std::sort(v.rbegin(), v.rend());
                std::printf("%s\n", k ? " self" : " inclusive");
                for (size_t i = 0; i < v.size() && i < (k ? 14u : 34u); i++) std::printf("  %5.1f%% %s\n", 100. * v[i].first / total, v[i].second.c_str());
            }
        }
    }
};
