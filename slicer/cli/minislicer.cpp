// Mini-Slicer command line front end: slices one STL or one 3MF with the trimmed OrcaSlicer 2.5.3 core.
//
//   minislicer --config-from-gcode ref.gcode -o out.gcode model.stl   (test mode: Orca's final settings)
//
// The model is placed like OrcaSlicer's CLI with --arrange 1 --orient 0 (see plate.cpp).
#include "libslic3r/libslic3r.h"
#include "libslic3r/Model.hpp"
#include "libslic3r/Print.hpp"
#include "libslic3r/PrintConfig.hpp"
#include "libslic3r/GCode/GCodeProcessor.hpp"
#include "libslic3r/Utils.hpp"
#include "libslic3r/Format/STL.hpp"
#include "libslic3r/Preset.hpp"
#include "cli_config.hpp"
#include "plate.hpp"
#include <boost/algorithm/string/predicate.hpp>
namespace minislicer { void dump_print(const Slic3r::Print &, const std::string &); }

#include <boost/log/trivial.hpp>
#include <tbb/task_arena.h>
#include <mutex>
#include <atomic>
#ifdef __EMSCRIPTEN__
#include <emscripten.h>
#include <pthread.h>
#endif
#include <memory>
#include <chrono>
#include <clocale>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <string>

using namespace Slic3r;

// Model::read_from_file() for an .stl, without the other formats (3MF, AMF, OBJ, ...).
static Model load_stl_model(const std::string &input_file)
{
    Model model;
    if (!load_stl(input_file.c_str(), &model, nullptr, nullptr))
        throw Slic3r::RuntimeError("Loading of a model file failed.");
    if (model.objects.empty())
        throw Slic3r::RuntimeError("The supplied file couldn't be read because it's empty.");
    for (ModelObject *o : model.objects)
        o->input_file = input_file;
    model.add_default_instances();
    return model;
}

// The prepared 3MF of a multi-colour model (see web/multi-3mf.js), read by Orca's own importer
static Model load_3mf_model(const std::string &input_file)
{
    DynamicPrintConfig        config;
    ConfigSubstitutionContext substitutions(ForwardCompatibilitySubstitutionRule::Enable);
    PlateDataPtrs             plates;
    Model model = Model::read_from_file(input_file, &config, &substitutions,
                                        LoadStrategy::LoadModel | LoadStrategy::LoadConfig | LoadStrategy::AddDefaultInstances, &plates);
    release_PlateData_list(plates);
    return model;
}

// Thumbnails for the printer display: Orca's GUI renders them with OpenGL; the Mini-Slicer has no
// renderer, so the app renders the model and leaves raw RGBA images (rows bottom-up, like
// glReadPixels) as DIR/<W>x<H>.rgba. Orca's own code compresses and writes them (QOI/PNG).
// Sizes without a file are left out.
static ThumbnailsGeneratorCallback thumbnails_from_dir(const std::string &dir)
{
    return [dir](const ThumbnailsParams &params) {
        ThumbnailsList list;
        for (const Vec2d &size : params.sizes) {
            const unsigned w = unsigned(size.x()), h = unsigned(size.y());
            std::ifstream f(dir + "/" + std::to_string(w) + "x" + std::to_string(h) + ".rgba", std::ios::binary);
            if (!f)
                continue;
            ThumbnailData d;
            d.set(w, h);
            f.read(reinterpret_cast<char *>(d.pixels.data()), std::streamsize(d.pixels.size()));
            if (f.gcount() == std::streamsize(d.pixels.size()))
                list.push_back(std::move(d));
        }
        return list;
    };
}

static int usage()
{
    std::cerr << "usage: minislicer --version\n"
                 "       minislicer --printer P.json --process Q.json --filament F.json [--filament F2.json ...] [--set key=value ...]\n"
                 "                  [--filament-id N] [--arrange 0|1|2] [--threads N] [--thumbnails DIR] -o OUT.gcode MODEL.stl|MODEL.3mf\n"
                 "       (one --filament per extruder; --filament-id: extruder for an STL, from 1; --arrange 0: keep the layout of the 3MF,\n"
                 "        2: keep it if the parts and the prime tower do not collide; exit code 4: they collide)\n"
                 "       (diagnosis: --dump FILE writes layers, curled lines and extrusions after slicing)\n"
                 "       minislicer --config-from-gcode FILE.gcode -o OUT.gcode MODEL.stl   (test: Orca's final settings)\n";
    return 2;
}

// Progress for the browser: posted to the module's main thread (the app's Web Worker).
static void report_progress(int percent, const std::string &text)
{
#ifdef __EMSCRIPTEN__
    MAIN_THREAD_ASYNC_EM_ASM({ if (Module.onProgress) Module.onProgress($0, UTF8ToString($1)); _free($1); },
                             percent, strdup(text.c_str()));
#else
    std::cerr << percent << "% " << text << "\n";
#endif
}

// The running job, for minislicer_cancel() (called from another thread)
static std::mutex g_print_mutex;
static Print     *g_print = nullptr;
// A cancel can come before the Print exists (loading the STL, placing it): remember it
// for the whole job, otherwise it is lost and the job runs to the end (Etappe 5, phone).
static std::atomic<bool> g_cancel_requested{false};
static void throw_if_cancel_requested()
{
    if (g_cancel_requested.load(std::memory_order_acquire)) throw CanceledException();
}

static int run(int argc, char **argv)
{
    std::setlocale(LC_ALL, "C");
    std::string cfg_gcode, out, stl, printer_file, process_file, thumbs_dir, dump_file;
    std::vector<std::string> filament_files;
    std::vector<std::pair<std::string, std::string>> overrides;
    int loglevel = 1, threads = 0, arrange = 1;
    std::vector<int> filament_ids;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        // Version of the OrcaSlicer sources the kernel is trimmed from (orca/version.inc)
        if (a == "--version") { std::cout << "minislicer " << SoftFever_VERSION << " (OrcaSlicer core)\n"; return 0; }
        if (a == "--config-from-gcode" && i + 1 < argc) cfg_gcode = argv[++i];
        else if (a == "--printer" && i + 1 < argc) printer_file = argv[++i];
        else if (a == "--process" && i + 1 < argc) process_file = argv[++i];
        else if (a == "--filament" && i + 1 < argc) filament_files.push_back(argv[++i]);
        else if (a == "--filament-id" && i + 1 < argc) filament_ids = {std::stoi(argv[++i])};
        else if (a == "--arrange" && i + 1 < argc) arrange = std::stoi(argv[++i]);
        else if (a == "--set" && i + 1 < argc) {
            std::string kv = argv[++i];
            size_t eq = kv.find('=');
            if (eq == std::string::npos) return usage();
            overrides.emplace_back(kv.substr(0, eq), kv.substr(eq + 1));
        }
        else if ((a == "-o" || a == "--output") && i + 1 < argc) out = argv[++i];
        else if (a == "--loglevel" && i + 1 < argc) loglevel = std::stoi(argv[++i]);
        else if (a == "--threads" && i + 1 < argc) threads = std::stoi(argv[++i]);
        else if (a == "--thumbnails" && i + 1 < argc) thumbs_dir = argv[++i];
        else if (a == "--dump" && i + 1 < argc) dump_file = argv[++i];   // diagnosis: slicing state as text
        else if (!a.empty() && a[0] != '-') stl = a;
        else return usage();
    }
    bool from_profiles = !printer_file.empty() && !process_file.empty() && !filament_files.empty();
    if ((cfg_gcode.empty() && !from_profiles) || out.empty() || stl.empty())
        return usage();
    set_logging_level(loglevel);
    // A limited thread count runs the whole job in a task arena of that size: Orca's
    // name_tbb_thread_pool_threads_set_locale() waits for max_concurrency() threads, which
    // global_control does not lower, so a global limit hangs (Etappe 2).
    tbb::task_arena arena(threads > 0 ? threads : tbb::task_arena::automatic);
    int rc = 0;
    arena.execute([&] {
    try {
        auto t0 = std::chrono::steady_clock::now();
        DynamicPrintConfig config;
        std::vector<std::vector<DynamicPrintConfig>> extruder_filament_info;
        if (from_profiles) {
            DynamicPrintConfig cli_options;
            for (const auto &[key, value] : overrides) {
                ConfigSubstitutionContext ctx(ForwardCompatibilitySubstitutionRule::Disable);
                if (!print_config_def.has(key))
                    throw Slic3r::RuntimeError("unknown setting " + key);
                cli_options.set_deserialize(key, value, ctx);
            }
            std::vector<minislicer::PresetFile> filaments;
            for (const std::string &file : filament_files)
                filaments.push_back(minislicer::load_config_file(file));
            DynamicPrintConfig m_print_config = minislicer::assemble_config(minislicer::load_config_file(printer_file),
                                                                            minislicer::load_config_file(process_file),
                                                                            std::move(filaments), cli_options);
            config = minislicer::plate_config(m_print_config, cli_options, extruder_filament_info);
        } else {
            config.apply(FullPrintConfig::defaults());
            ConfigSubstitutions subs = config.load_from_gcode_file(cfg_gcode, ForwardCompatibilitySubstitutionRule::Enable);
            for (const ConfigSubstitution &s : subs)
                std::cerr << "config substitution: " << s.opt_def->opt_key << " = " << s.old_value << "\n";
            config.normalize_fdm();
        }

        const DynamicPrintConfig full_config = config;
        // Once more with Orca's arrangement if the layout of the file leaves no room for the tower (--arrange 2)
        for (bool again = true; again;) {
        again  = false;
        config = full_config;
        throw_if_cancel_requested();
        const bool is_3mf = boost::algorithm::iends_with(stl, ".3mf");
        Model model = is_3mf ? load_3mf_model(stl) : load_stl_model(stl);
        throw_if_cancel_requested();
        model.curr_plate_index = 0;
        if (!is_3mf)
            for (ModelObject *o : model.objects) {
                if (!filament_ids.empty())
                    o->config.set_key_value("extruder", new ConfigOptionInt(filament_ids.front()));
                o->ensure_on_bed();
            }
        if (arrange == 1 || !is_3mf)
            minislicer::arrange_plate(model, config, is_3mf ? std::vector<int>() : filament_ids);
        for (ModelObject *o : model.objects)
            o->ensure_on_bed();
        minislicer::fit_wipe_tower(model, config, is_3mf, arrange == 1);
        minislicer::check_print_volume(model, config);
        for (ModelObject *o : model.objects)
            for (ModelInstance *mi : o->instances)
                mi->use_loaded_id_for_label = true;
        throw_if_cancel_requested();

        Print print;
        struct Registration {
            explicit Registration(Print *p) { std::lock_guard<std::mutex> l(g_print_mutex); g_print = p; }
            ~Registration() { std::lock_guard<std::mutex> l(g_print_mutex); g_print = nullptr; }
        } registration(&print);
        print.set_plate_origin(Vec3d::Zero());
        if (!extruder_filament_info.empty())
            print.set_extruder_filament_info(extruder_filament_info);
        print.apply(model, config);
        std::vector<StringObjectException> warnings;
        StringObjectException err = print.validate(&warnings);
        // The layout of the file leaves no room for the prime tower: once more with Orca's arrangement
        auto rearrange = [&] {
            if (arrange != 2 || !is_3mf) return false;
            std::cerr << "rearranged\n";
            arrange = 1;
            return again = true;
        };
        if (!err.string.empty()) {
            if (rearrange()) continue;
            throw Slic3r::RuntimeError(err.string);
        }
        for (const auto &w : warnings)
            std::cerr << "warning: " << w.string << "\n";
        // As Orca's own front end (src/OrcaSlicer.cpp, "update information for brim"): the auto brim
        // width reads material and speeds from these static tables. Without this call they keep their
        // defaults (no material, speed 0) and auto_brim comes out narrower than in Orca.
        {
            const auto *ft = config.option<ConfigOptionStrings>("filament_type");
            const int filament_count = ft != nullptr && !ft->values.empty() ? int(ft->values.size()) : 1;
            Model::setExtruderParams(config, filament_count);
            Model::setPrintSpeedTable(config, print.config());
        }
        print.set_status_callback([](const PrintBase::SlicingStatus &s) {
            if (!s.text.empty()) report_progress(s.percent, s.text);
        });
        {   // a cancel that came in before g_print was registered (or before apply())
            std::lock_guard<std::mutex> l(g_print_mutex);
            if (g_cancel_requested.load(std::memory_order_acquire)) print.cancel();
        }
        print.process();
        if (!dump_file.empty()) minislicer::dump_print(print, dump_file);
        // CLI::run: CLI_GCODE_PATH_CONFLICTS
        if (const std::string conflict = print.get_conflict_string(); !conflict.empty()) {
            if (rearrange()) continue;
            std::cerr << "error: " << conflict << "\n";
            rc = 4;
            break;
        }
        GCodeProcessorResult result;
        print.export_gcode(out, &result, thumbs_dir.empty() ? nullptr : thumbnails_from_dir(thumbs_dir));
        // For the app; the comments in the G-code do not tell it
        if (const auto &volumes = result.print_statistics.wipe_tower_volumes_per_extruder; !volumes.empty()) {
            double grams = 0.;
            for (const auto &[filament, volume] : volumes)
                grams += volume * 0.001 * (filament < result.filament_densities.size() ? result.filament_densities[filament] : 0.);
            std::cerr << "tower_g " << grams << "\n";
        }
        }
        auto t1 = std::chrono::steady_clock::now();
        std::cerr << "done in " << std::chrono::duration<double>(t1 - t0).count() << " s\n";
    } catch (const CanceledException &) {
        std::cerr << "canceled\n";
        rc = 3;
    } catch (const std::exception &e) {
        std::cerr << "error: " << e.what() << "\n";
        rc = 1;
    }
    });
    return rc;
}

#ifdef __EMSCRIPTEN__
// Browser: stops the running job; it ends with Module.onDone(3).
extern "C" EMSCRIPTEN_KEEPALIVE void minislicer_cancel()
{
    std::lock_guard<std::mutex> l(g_print_mutex);
    g_cancel_requested.store(true, std::memory_order_release);
    if (g_print != nullptr)
        g_print->cancel();
}

// Browser entry: starts one slicing job on its own thread and returns at once, so the module's
// main thread stays free to start TBB's worker threads. Module.onDone(rc) is called at the end.
extern "C" EMSCRIPTEN_KEEPALIVE int minislicer_start(int argc, char **argv)
{
    std::vector<std::string> args(argv, argv + argc);
    g_cancel_requested.store(false, std::memory_order_release);
    pthread_attr_t attr;
    pthread_attr_init(&attr);
    pthread_attr_setstacksize(&attr, 8 << 20);
    auto *job = new std::vector<std::string>(std::move(args));
    pthread_t tid;
    int err = pthread_create(&tid, &attr, [](void *p) -> void * {
        std::unique_ptr<std::vector<std::string>> a(static_cast<std::vector<std::string> *>(p));
        std::vector<char *> av;
        for (std::string &s : *a) av.push_back(s.data());
        av.push_back(nullptr);
        int rc = run(int(a->size()), av.data());
        std::cerr.flush();
        MAIN_THREAD_ASYNC_EM_ASM({ if (Module.onDone) Module.onDone($0); }, rc);
        return nullptr;
    }, job);
    pthread_attr_destroy(&attr);
    if (err != 0) { delete job; return -1; }
    pthread_detach(tid);
    return 0;
}
#else
int main(int argc, char **argv) { return run(argc, argv); }
#endif
