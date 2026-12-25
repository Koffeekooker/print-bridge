// Settings assembly of OrcaSlicer 2.5.3's command line (src/OrcaSlicer.cpp, CLI::run), reduced to what the
// Mini-Slicer needs: one printer, one process, one filament preset per extruder (or one), no project settings.
// The steps and their order follow the original so the final configuration matches Orca's byte for byte.
#pragma once
#include "libslic3r/PrintConfig.hpp"
#include <string>
#include <vector>

namespace minislicer {

struct PresetFile {
    Slic3r::DynamicPrintConfig config;
    std::string type;        // machine | process | filament
    std::string name;
    std::string from;        // system | user
    std::string filament_id;
    std::string inherits;    // parent system preset of a user preset
};

// CLI::run, lambda load_config_file: read one preset JSON and resolve its "inherits" chain
// (system presets are resolved from the vendor tree next to the file, as Orca does).
PresetFile load_config_file(const std::string &file);

// CLI::run from loading the presets up to the final "m_print_config.apply(fff_print_config)".
// cli_options are settings given on the command line (Orca: m_extra_config).
Slic3r::DynamicPrintConfig assemble_config(PresetFile machine, PresetFile process, std::vector<PresetFile> filaments,
                                           const Slic3r::DynamicPrintConfig &cli_options);

// CLI::run, per plate before print->apply(): the configuration the slicer gets. extruder_filament_info is for
// Print::set_extruder_filament_info(); it stays empty for a printer with one extruder.
Slic3r::DynamicPrintConfig plate_config(const Slic3r::DynamicPrintConfig &m_print_config,
                                        const Slic3r::DynamicPrintConfig &cli_options,
                                        std::vector<std::vector<Slic3r::DynamicPrintConfig>> &extruder_filament_info);

} // namespace minislicer
