// SPDX-License-Identifier: Apache-2.0
// Exercise Android's real dependency resolver with file-only module operations.
#include <exthandler/exthandler.h>
#include <modprobe/modprobe.h>
#include <modprobe/utils.h>

#include <filesystem>
#include <fstream>
#include <iostream>
#include <mutex>
#include <set>

namespace fs = std::filesystem;

static fs::path directory;
static fs::path mount_point;

std::string ModuleConfig::GetKernelCmdline() { return {}; }

android::base::Result<std::string> RunExternalHandler(const std::string&, uid_t, gid_t,
        std::unordered_map<std::string, std::string>&) {
    return android::base::Error() << "No external operations in host tests";
}

bool Modprobe::ModuleExists(const std::string& name) {
    if (blocklist_enabled && module_blocklist_.count(name)) return false;
    const auto deps = GetDependencies(name);
    if (deps.empty()) return false;
    const fs::path target(deps.front());
    return target.parent_path() == mount_point && fs::is_regular_file(directory / target.filename());
}

bool Modprobe::Insmod(const std::string& path, const std::string&) {
    const auto name = android::modprobe::CanonicalizeModulePath(path);
    if (!ModuleExists(name) || fs::path(path).parent_path() != mount_point) return false;
    std::lock_guard lock(module_loaded_lock_);
    if (module_loaded_.emplace(name).second) module_count_++;
    module_loaded_paths_.emplace(path);
    return true;
}

bool Modprobe::Rmmod(const std::string&) { return false; }

int main(int argc, char** argv) {
    if (argc != 5) return 2;
    directory = argv[1];
    mount_point = argv[2];
    const std::string mode(argv[3]);
    if (mode != "sequential" && mode != "parallel") return 2;
    const std::string load_file(argv[4]);
    std::ifstream list(directory / load_file);
    std::set<std::string> wanted;
    for (std::string name; list >> name;) {
        if (!wanted.insert(android::modprobe::CanonicalizeModulePath(name)).second) return 3;
    }
    if (wanted.empty() || !list.eof()) return 3;
    Modprobe resolver({directory.string()}, load_file, true);
    const bool ok = mode == "parallel"
            ? resolver.LoadModulesParallel(8, Modprobe::LoadParallelMode::NORMAL, false)
            : resolver.LoadListedModules(mount_point == "/lib/modules");
    std::cout << mount_point.string() << "/" << load_file << " loaded=" << resolver.GetModuleCount() << "/"
              << wanted.size() << " mode=" << mode << " status=" << ok << std::endl;
    return ok && wanted.size() == static_cast<size_t>(resolver.GetModuleCount()) ? 0 : 1;
}
