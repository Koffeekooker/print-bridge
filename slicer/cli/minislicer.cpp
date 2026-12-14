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
#include "libslic3r/Arrange.hpp"
#include "libslic3r/ModelArrange.hpp"

#include <boost/log/trivial.hpp>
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

static int usage()
{
    std::cerr << "usage: minislicer --config-from-gcode FILE.gcode -o OUT.gcode MODEL.stl\n";
    return 2;
}

int main(int argc, char **argv)
{
    std::setlocale(LC_ALL, "C");
    std::string cfg_gcode, out, stl;
    int loglevel = 1;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--config-from-gcode" && i + 1 < argc) cfg_gcode = argv[++i];
        else if ((a == "-o" || a == "--output") && i + 1 < argc) out = argv[++i];
        else if (a == "--loglevel" && i + 1 < argc) loglevel = std::stoi(argv[++i]);
        else if (!a.empty() && a[0] != '-') stl = a;
        else return usage();
    }
    if (cfg_gcode.empty() || out.empty() || stl.empty())
        return usage();
    set_logging_level(loglevel);

    try {
        auto t0 = std::chrono::steady_clock::now();
        DynamicPrintConfig config;
        config.apply(FullPrintConfig::defaults());
        ConfigSubstitutions subs = config.load_from_gcode_file(cfg_gcode, ForwardCompatibilitySubstitutionRule::Enable);
        for (const ConfigSubstitution &s : subs)
            std::cerr << "config substitution: " << s.opt_def->opt_key << " = " << s.old_value << "\n";
        config.normalize_fdm();

        Model model = Model::read_from_file(stl, nullptr, nullptr, LoadStrategy::AddDefaultInstances);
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
