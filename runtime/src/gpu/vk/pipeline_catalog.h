// Distributable pipeline SETTINGS only. Keep this model free of shader::Program,
// SPIR-V, instruction/header bytes, resource chunks and native cache objects.
#pragma once
#include <array>
#include <functional>
#include <string>
#include "gpu/vk/pipeline_warmup_cache.h"
#include "hwder/game_profile.h"

namespace gpu::catalog {
using Digest = std::array<u8, 32>;
constexpr size_t kMaxBytes = 16 * 1024 * 1024;
constexpr u32 kMaxSourceBytes = 0x100050;
constexpr u64 kTitleId = HW_GAME_TITLE_ID;
struct Locator {
    // Relative RomFS filename, or "exefs/<module>" for code kept in one of the game's executable modules (offset then
    // in the module's memory image, segments at their load offsets); never a host path.
    std::string resource;
    u64 offset = 0;        // SPH offset inside the uncompressed NVN resource (compute: code offset, no SPH)
    u32 size = 0;          // SPH through terminating BRA, inclusive
    Digest sha256{};
};
struct Stage {
    bool present = false;
    Locator source;
    u64 attributes = 0;
    u32 render_targets = 0, bound_buffer = 2;
    shader::Options options{};
};
struct Program {
    u64 key = 0, expected_translation = 0;
    std::array<Stage, 5> stages{};
};
struct Pipeline { u32 program = 0; warmup::PipelineKey key{}; };
// A compute program. Fire Emblem Warriors keeps the big ones (the battle effects, ~12 thousand instructions, seconds
// each in a driver's compiler) in its main executable, not in the RomFS: source.resource is then "exefs/<module>",
// offset is in the module's memory image (segments at their load offsets) and size is the code through the final
// branch. The translation depends only on the code, the workgroup size and the shared memory size.
struct ComputeProgram {
    u64 key = 0, expected_translation = 0;  // key as recorded (informational: preparation hashes the bytes again)
    Locator source;
    u32 local[3] = {1, 1, 1}, shared_memory = 0;
};
struct Catalog {
    u64 build = 0, title = kTitleId;
    u32 game_version = 0;
    std::string scope;  // collector-supplied stage/route; not a coverage guarantee
    std::vector<Program> programs;
    std::vector<Pipeline> pipelines;
    std::vector<ComputeProgram> compute;  // schema 2; a file without compute programs is still written as schema 1
};
using Status = warmup::Status;
bool safe_resource(const std::string& path);
Digest digest(const void* bytes, size_t size);
bool source_identity(const u8* bytes, size_t available, u32 stage, u32& size, Digest& sha);
Status encode(const Catalog& value, std::vector<u8>& out);
Status decode(const std::vector<u8>& bytes, u64 build, u32 game_version, Catalog& out);
Status load(const char* path, u64 build, u32 game_version, Catalog& out);
Status save(const char* path, const Catalog& value);

// The reader must freshly read the selected local game resource. Resolution is
// checked again here before translation. No private warmup-cache input exists.
using ReadSource = std::function<bool(const Locator&, std::vector<u8>&)>;
struct Progress { u32 done = 0, total = 0, resolved = 0, unresolved = 0; };
warmup::Cache prepare(const Catalog&, const ReadSource&, const std::function<void(const Progress&)>& progress);

// Compute: the code is read (ReadSource gets the exact locator), checked by size and SHA-256 and translated here.
// key is the renderer's compute key computed from those bytes (hash_key), not the recorded one.
constexpr u32 kMaxComputePrograms = 512;
bool exefs_module(const std::string& resource, std::string* module = nullptr);  // "exefs/main" -> "main"
u64 compute_fingerprint(const shader::Program&);
struct PreparedCompute { u64 key = 0, shader_key = 0; shader::Program program; };
using ComputeKey = std::function<u64(shader::Environment&, const u32 local[3], u32 shared_memory)>;
std::vector<PreparedCompute> prepare_compute(const Catalog&, const ReadSource&, const ComputeKey& hash_key,
                                             const std::function<void(const Progress&)>& progress);
}  // namespace gpu::catalog
