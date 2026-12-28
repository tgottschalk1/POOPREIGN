// Hardware-only input reader outside Nightreign/Steam's per-process input layer.
// Never injects input or accesses game memory. Exits when its parent exits.
#include "platform/arena_pad_shared.hpp"
#include <cstdlib>
#include <tlhelp32.h>

DWORD FindGame() {
    const HANDLE snapshot=CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS,0);
    if(snapshot==INVALID_HANDLE_VALUE)return 0;
    PROCESSENTRY32W entry{};entry.dwSize=sizeof(entry);DWORD pid=0;
    if(Process32FirstW(snapshot,&entry))do {
        if(_wcsicmp(entry.szExeFile,L"nightreign.exe")==0){pid=entry.th32ProcessID;break;}
    }while(Process32NextW(snapshot,&entry));
    CloseHandle(snapshot);return pid;
}

int wmain(int argc,wchar_t** argv) {
    using namespace nbl::platform;
    if(argc!=2) return 2;
    const bool watch=_wcsicmp(argv[1],L"--watch")==0;
    DWORD pid=watch ? 0 : wcstoul(argv[1],nullptr,10);
    for(int attempt=0;watch && !pid && attempt<1200;attempt++){pid=FindGame();if(!pid)Sleep(100);}
    if(!pid)return 5;
    const HANDLE parent=OpenProcess(SYNCHRONIZE,FALSE,pid);
    if(!parent) return 3;
    const auto name=ArenaPadName(pid);
    const HANDLE mapping=CreateFileMappingW(INVALID_HANDLE_VALUE,nullptr,PAGE_READWRITE,0,sizeof(ArenaPads),name.c_str());
    const HANDLE mutex=CreateMutexW(nullptr,FALSE,(name+L"_lock").c_str());
    auto* shared=mapping ? static_cast<ArenaPads*>(MapViewOfFile(mapping,FILE_MAP_WRITE,0,0,sizeof(ArenaPads))) : nullptr;
    if(!shared || !mutex) return 4;
    while(WaitForSingleObject(parent,8)==WAIT_TIMEOUT) {
        ArenaPads next;
        next.timestamp=GetTickCount64();
        for(DWORD slot=0;slot<XUSER_MAX_COUNT;slot++)next.results[slot]=XInputGetState(slot,&next.states[slot]);
        const DWORD locked=WaitForSingleObject(mutex,20);
        if(locked==WAIT_OBJECT_0 || locked==WAIT_ABANDONED) { *shared=next; ReleaseMutex(mutex); }
    }
    UnmapViewOfFile(shared); CloseHandle(mutex); CloseHandle(mapping); CloseHandle(parent);
    return 0;
}
