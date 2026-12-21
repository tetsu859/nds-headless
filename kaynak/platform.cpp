// melonDS çekirdeği için ekransız Platform katmanı.
// Pencere, ses, ağ, kamera, mikrofon yok. Dosya işleri düz stdio; iş parçacıkları std.
// Lisans: GPLv3 ya da sonrası (melonDS ile aynı), bkz. emu/LISANS.md.

#include <cstdio>
#include <cstdarg>
#include <cstring>
#include <string>
#include <thread>
#include <mutex>
#include <condition_variable>
#include <chrono>
#include <functional>
#include <sys/stat.h>
#include <unistd.h>
#include <dlfcn.h>

#include "Platform.h"
#include "SPI_Firmware.h"

namespace melonDS
{
namespace Platform
{

int EmuLogLevel = 2; // 0 hepsi, 1 bilgi, 2 uyarı, 3 hata, 4 sessiz
std::string EmuLocalDir = ".";

void SignalStop(StopReason reason, void* userdata) {}

static std::string kip(FileMode mode)
{
    std::string m;
    if (mode & FileMode::Append) m = (mode & FileMode::Read) ? "a+" : "a";
    else if (mode & FileMode::Write)
    {
        if (mode & FileMode::Preserve) m = "r+";
        else m = (mode & FileMode::Read) ? "w+" : "w";
    }
    else m = "r";
    if (!(mode & FileMode::Text)) m += "b";
    return m;
}

FileHandle* OpenFile(const std::string& path, FileMode mode)
{
    if ((mode & FileMode::ReadWrite) == FileMode::None) return nullptr;
    bool var = access(path.c_str(), F_OK) == 0;
    if ((mode & FileMode::Write) && (mode & FileMode::Preserve) && !var)
    {
        if (mode & FileMode::NoCreate) return nullptr;
        FILE* t = fopen(path.c_str(), "wb");
        if (t) fclose(t);
    }
    if (!(mode & FileMode::Write) && !var) return nullptr;
    return reinterpret_cast<FileHandle*>(fopen(path.c_str(), kip(mode).c_str()));
}

std::string GetLocalFilePath(const std::string& filename)
{
    if (!filename.empty() && filename[0] == '/') return filename;
    return EmuLocalDir + "/" + filename;
}

FileHandle* OpenLocalFile(const std::string& path, FileMode mode)
{
    return OpenFile(GetLocalFilePath(path), mode);
}

bool FileExists(const std::string& name) { return access(name.c_str(), F_OK) == 0; }
bool LocalFileExists(const std::string& name) { return FileExists(GetLocalFilePath(name)); }
bool CheckFileWritable(const std::string& filepath) { return false; }
bool CheckLocalFileWritable(const std::string& filepath) { return false; }

static FILE* F(FileHandle* f) { return reinterpret_cast<FILE*>(f); }
bool CloseFile(FileHandle* file) { return fclose(F(file)) == 0; }
bool IsEndOfFile(FileHandle* file) { return feof(F(file)) != 0; }
bool FileReadLine(char* str, int count, FileHandle* file) { return fgets(str, count, F(file)) != nullptr; }
u64 FilePosition(FileHandle* file) { return ftell(F(file)); }
bool FileSeek(FileHandle* file, s64 offset, FileSeekOrigin origin)
{
    int o = origin == FileSeekOrigin::Start ? SEEK_SET : origin == FileSeekOrigin::Current ? SEEK_CUR : SEEK_END;
    return fseek(F(file), offset, o) == 0;
}
void FileRewind(FileHandle* file) { rewind(F(file)); }
u64 FileRead(void* data, u64 size, u64 count, FileHandle* file) { return fread(data, size, count, F(file)); }
bool FileFlush(FileHandle* file) { return fflush(F(file)) == 0; }
u64 FileWrite(const void* data, u64 size, u64 count, FileHandle* file) { return fwrite(data, size, count, F(file)); }
u64 FileWriteFormatted(FileHandle* file, const char* fmt, ...)
{
    va_list a; va_start(a, fmt); int r = vfprintf(F(file), fmt, a); va_end(a); return r;
}
u64 FileLength(FileHandle* file)
{
    long p = ftell(F(file)); fseek(F(file), 0, SEEK_END); long l = ftell(F(file)); fseek(F(file), p, SEEK_SET); return l;
}

void Log(LogLevel level, const char* fmt, ...)
{
    if ((int)level < EmuLogLevel) return;
    va_list a; va_start(a, fmt); vfprintf(stderr, fmt, a); va_end(a);
}

struct Thread { std::thread t; };
Thread* Thread_Create(std::function<void()> func) { auto* t = new Thread; t->t = std::thread(func); return t; }
void Thread_Free(Thread* thread) { if (thread->t.joinable()) thread->t.detach(); delete thread; }
void Thread_Wait(Thread* thread) { if (thread->t.joinable()) thread->t.join(); }

struct Semaphore { std::mutex m; std::condition_variable c; int n = 0; };
Semaphore* Semaphore_Create() { return new Semaphore; }
void Semaphore_Free(Semaphore* s) { delete s; }
void Semaphore_Reset(Semaphore* s) { std::lock_guard<std::mutex> l(s->m); s->n = 0; }
void Semaphore_Wait(Semaphore* s) { std::unique_lock<std::mutex> l(s->m); s->c.wait(l, [s]{ return s->n > 0; }); s->n--; }
bool Semaphore_TryWait(Semaphore* s, int timeout_ms)
{
    std::unique_lock<std::mutex> l(s->m);
    if (!s->c.wait_for(l, std::chrono::milliseconds(timeout_ms), [s]{ return s->n > 0; })) return false;
    s->n--; return true;
}
void Semaphore_Post(Semaphore* s, int count) { { std::lock_guard<std::mutex> l(s->m); s->n += count; } s->c.notify_all(); }

struct Mutex { std::mutex m; };
Mutex* Mutex_Create() { return new Mutex; }
void Mutex_Free(Mutex* m) { delete m; }
void Mutex_Lock(Mutex* m) { m->m.lock(); }
void Mutex_Unlock(Mutex* m) { m->m.unlock(); }
bool Mutex_TryLock(Mutex* m) { return m->m.try_lock(); }

void Sleep(u64 usecs) { std::this_thread::sleep_for(std::chrono::microseconds(usecs)); }
u64 GetMSCount() { return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
u64 GetUSCount() { return std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now().time_since_epoch()).count(); }

// Oyun kaydı: capi.cpp yakalar (bellekteki kayıt, diske yazılmaz).
void EmuOnNDSSave(const u8* savedata, u32 savelen, u32 writeoffset, u32 writelen, void* userdata);
void WriteNDSSave(const u8* savedata, u32 savelen, u32 writeoffset, u32 writelen, void* userdata)
{ EmuOnNDSSave(savedata, savelen, writeoffset, writelen, userdata); }
void WriteGBASave(const u8*, u32, u32, u32, void*) {}
void WriteFirmware(const Firmware&, u32, u32, void*) {}
void WriteDateTime(int, int, int, int, int, int, void*) {}

void MP_Begin(void*) {}
void MP_End(void*) {}
int MP_SendPacket(u8*, int, u64, void*) { return 0; }
int MP_RecvPacket(u8*, u64*, void*) { return 0; }
int MP_SendCmd(u8*, int, u64, void*) { return 0; }
int MP_SendReply(u8*, int, u64, u16, void*) { return 0; }
int MP_SendAck(u8*, int, u64, void*) { return 0; }
int MP_RecvHostPacket(u8*, u64*, void*) { return 0; }
u16 MP_RecvReplies(u8*, u64, u16, void*) { return 0; }
int Net_SendPacket(u8*, int len, void*) { return len; }
int Net_RecvPacket(u8*, void*) { return 0; }

void Camera_Start(int, void*) {}
void Camera_Stop(int, void*) {}
void Camera_CaptureFrame(int, u32* frame, int width, int height, bool, void*) { memset(frame, 0, width * height * 2); }

void Mic_Start(void*) {}
void Mic_Stop(void*) {}
int Mic_ReadInput(s16*, int, void*) { return 0; }

AACDecoder* AAC_Init() { return nullptr; }
void AAC_DeInit(AACDecoder*) {}
bool AAC_Configure(AACDecoder*, int, int) { return false; }
bool AAC_DecodeFrame(AACDecoder*, const void*, int, void*, int) { return false; }

bool Addon_KeyDown(KeyType, void*) { return false; }
void Addon_RumbleStart(u32, void*) {}
void Addon_RumbleStop(void*) {}
float Addon_MotionQuery(MotionQueryType type, void*) { return type == MotionAccelerationZ ? 9.80665f : 0.f; }

DynamicLibrary* DynamicLibrary_Load(const char* lib) { return (DynamicLibrary*)dlopen(lib, RTLD_NOW | RTLD_LOCAL); }
void DynamicLibrary_Unload(DynamicLibrary* lib) { if (lib) dlclose(lib); }
void* DynamicLibrary_LoadFunction(DynamicLibrary* lib, const char* name) { return lib ? dlsym(lib, name) : nullptr; }

}
}
