// The parts of OrcaSlicer 2.5.3 src/slic3r/GUI/PartPlate.cpp and CLI::run() that put the objects and the
// prime tower on the (one) plate. Orca keeps them in GUI classes that the Mini-Slicer does not have.
#pragma once
#include <vector>

#include "libslic3r/Model.hpp"
#include "libslic3r/PrintConfig.hpp"

namespace minislicer {

// CLI::run with --arrange 1, --orient 0 and "duplicate_count == 0 && plate_to_slice == 0". filament_ids is
// --load-filament-ids for an STL (empty: a 3MF, or a printer with one head); then it writes wipe_tower_x/y.
void arrange_plate(Slic3r::Model &model, Slic3r::DynamicPrintConfig &config, const std::vector<int> &filament_ids);

// CLI::run, "The stored (or default) tower position may not fit": right before slicing.
// A 3MF without project settings counts as made for the default bed (200 x 200 mm), and Orca keeps the tower
// inside of that size; with --arrange 0 the tower stays at its default position.
void fit_wipe_tower(const Slic3r::Model &model, Slic3r::DynamicPrintConfig &config, bool is_3mf, bool arranged);

// CLI::run, "update plate's bounding box to model": throws if an object is not completely on the plate.
void check_print_volume(Slic3r::Model &model, const Slic3r::DynamicPrintConfig &config);

} // namespace minislicer
