// Mini-Slicer command line front end: slices one STL with the trimmed OrcaSlicer 2.5.3 core.
//
//   minislicer --config-from-gcode ref.gcode -o out.gcode model.stl   (test mode: Orca's final settings)
//
// The model is placed like OrcaSlicer's CLI with --arrange 1 --orient 0: on the bed, its
// bounding box centred on the bed.
#include "libslic3r/libslic3r.h"
#include "libslic3r/Model.hpp"
#include "libslic3r/Print.hpp"
#include "libslic3r/PrintConfig.hpp"
#include "libslic3r/GCode/GCodeProcessor.hpp"
#include "libslic3r/Utils.hpp"
#include "libslic3r/Format/STL.hpp"
#include "libslic3r/Arrange.hpp"
#include "libslic3r/ModelArrange.hpp"
#include "libslic3r/Preset.hpp"
#include "cli_config.hpp"

#include <boost/log/trivial.hpp>
#include <tbb/global_control.h>
#include <memory>
#include <chrono>
#include <clocale>
#include <cstdio>
#include <iostream>
#include <string>

using namespace Slic3r;

// Place the single object like OrcaSlicer's CLI does with --arrange 1 (OrcaSlicer.cpp, CLI::run,
// "duplicate_count == 0 && plate_to_slice == 0"): one plate, no exclusion areas, no wipe tower.
static void place_on_bed(Model &model, const DynamicPrintConfig &config)
{
    using namespace arrangement;
    ArrangeParams params;
    params.allow_rotations                     = false;
    params.allow_multi_materials_on_same_plate = true;
    params.avoid_extrusion_cali_region         = false;
    params.clearance_height_to_rod             = config.opt_float("extruder_clearance_height_to_rod");
    params.clearance_height_to_lid             = config.opt_float("extruder_clearance_height_to_lid");
    params.clearance_radius                    = config.opt_float("extruder_clearance_radius");
    params.nozzle_height                       = config.opt_float("nozzle_height");
    params.align_center                        = config.option<ConfigOptionPoint>("best_object_pos")->value;
    params.printable_height                    = config.opt_float("printable_height");
    params.min_obj_distance                    = 0;
    if (auto *seq = config.option<ConfigOptionEnum<PrintSequence>>("print_sequence"))
        params.is_seq_print = seq->value == PrintSequence::ByObject;
    if (params.is_seq_print)
        params.bed_shrink_x = params.bed_shrink_y = BED_SHRINK_SEQ_PRINT;
    if (auto *ps = config.option<ConfigOptionEnum<PrinterStructure>>("printer_structure"))
        params.align_to_y_axis = ps->value == PrinterStructure::psI3;

    ArrangePolygons selected, unselected;
    for (ModelObject *mo : model.objects)
        for (ModelInstance *mi : mo->instances) {
            ArrangePolygon ap = get_instance_arrange_poly(mi, config);
            ap.itemid = int(selected.size());
            selected.emplace_back(std::move(ap));
        }
    update_arrange_items(selected, unselected, &config, params);
    Points beds = get_shrink_bedpts(&config, params);
    arrange(selected, unselected, beds, params);
    for (ArrangePolygon &ap : selected) {
        if (ap.bed_idx != 0)
            throw Slic3r::RuntimeError("the object does not fit on the bed");
        ap.apply();
    }
    for (ModelObject *mo : model.objects)
        mo->ensure_on_bed();
}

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

static int usage()
{
    std::cerr << "usage: minislicer --printer P.json --process Q.json --filament F.json [--set key=value ...] [--threads N] -o OUT.gcode MODEL.stl\n"
                 "       minislicer --config-from-gcode FILE.gcode -o OUT.gcode MODEL.stl   (test: Orca's final settings)\n";
    return 2;
}

int main(int argc, char **argv)
{
    std::setlocale(LC_ALL, "C");
    std::string cfg_gcode, out, stl, printer_file, process_file, filament_file;
    std::vector<std::pair<std::string, std::string>> overrides;
    int loglevel = 1, threads = 0;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--config-from-gcode" && i + 1 < argc) cfg_gcode = argv[++i];
        else if (a == "--printer" && i + 1 < argc) printer_file = argv[++i];
        else if (a == "--process" && i + 1 < argc) process_file = argv[++i];
        else if (a == "--filament" && i + 1 < argc) filament_file = argv[++i];
        else if (a == "--set" && i + 1 < argc) {
            std::string kv = argv[++i];
            size_t eq = kv.find('=');
            if (eq == std::string::npos) return usage();
            overrides.emplace_back(kv.substr(0, eq), kv.substr(eq + 1));
        }
        else if ((a == "-o" || a == "--output") && i + 1 < argc) out = argv[++i];
        else if (a == "--loglevel" && i + 1 < argc) loglevel = std::stoi(argv[++i]);
        else if (a == "--threads" && i + 1 < argc) threads = std::stoi(argv[++i]);
        else if (!a.empty() && a[0] != '-') stl = a;
        else return usage();
    }
    bool from_profiles = !printer_file.empty() && !process_file.empty() && !filament_file.empty();
    if ((cfg_gcode.empty() && !from_profiles) || out.empty() || stl.empty())
        return usage();
    set_logging_level(loglevel);
    std::unique_ptr<tbb::global_control> thread_limit;
    if (threads > 0)
        thread_limit = std::make_unique<tbb::global_control>(tbb::global_control::max_allowed_parallelism, size_t(threads));

    try {
        auto t0 = std::chrono::steady_clock::now();
        DynamicPrintConfig config;
        if (from_profiles) {
            DynamicPrintConfig cli_options;
            for (const auto &[key, value] : overrides) {
                ConfigSubstitutionContext ctx(ForwardCompatibilitySubstitutionRule::Disable);
                if (!print_config_def.has(key))
                    throw Slic3r::RuntimeError("unknown setting " + key);
                cli_options.set_deserialize(key, value, ctx);
            }
            DynamicPrintConfig m_print_config = minislicer::assemble_config(minislicer::load_config_file(printer_file),
                                                                            minislicer::load_config_file(process_file),
                                                                            minislicer::load_config_file(filament_file), cli_options);
            config = minislicer::plate_config(m_print_config, cli_options);
        } else {
            config.apply(FullPrintConfig::defaults());
            ConfigSubstitutions subs = config.load_from_gcode_file(cfg_gcode, ForwardCompatibilitySubstitutionRule::Enable);
            for (const ConfigSubstitution &s : subs)
                std::cerr << "config substitution: " << s.opt_def->opt_key << " = " << s.old_value << "\n";
            config.normalize_fdm();
        }

        Model model = load_stl_model(stl);
        if (model.objects.size() != 1)
            throw Slic3r::RuntimeError("expected exactly one object");
        ModelObject *obj = model.objects.front();
        obj->ensure_on_bed();

        place_on_bed(model, config);

        Print print;
        print.set_plate_origin(Vec3d::Zero());
        print.apply(model, config);
        std::vector<StringObjectException> warnings;
        StringObjectException err = print.validate(&warnings);
        if (!err.string.empty())
            throw Slic3r::RuntimeError(err.string);
        for (const auto &w : warnings)
            std::cerr << "warning: " << w.string << "\n";
        print.set_status_callback([](const PrintBase::SlicingStatus &s) {
            if (!s.text.empty()) std::cerr << s.percent << "% " << s.text << "\n";
        });
        print.process();
        GCodeProcessorResult result;
        print.export_gcode(out, &result, nullptr);
        auto t1 = std::chrono::steady_clock::now();
        std::cerr << "done in " << std::chrono::duration<double>(t1 - t0).count() << " s\n";
    } catch (const std::exception &e) {
        std::cerr << "error: " << e.what() << "\n";
        return 1;
    }
    return 0;
}
