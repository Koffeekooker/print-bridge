// See cli_config.hpp. Comments "CLI::run: ..." name the place in OrcaSlicer 2.5.3 src/OrcaSlicer.cpp.
#include "cli_config.hpp"

#include "libslic3r/Exception.hpp"
#include "libslic3r/FlushVolCalc.hpp"
#include "libslic3r/Preset.hpp"
#include "libslic3r/PresetBundle.hpp"
#include "libslic3r/Utils.hpp"

#include <algorithm>
#include <cmath>
#include <map>
#include <memory>
#include <set>

using namespace Slic3r;

namespace minislicer {

static const ForwardCompatibilitySubstitutionRule config_substitution_rule = ForwardCompatibilitySubstitutionRule::Enable;

// CLI::run, gcodes_key_set / load_default_gcodes_to_config()
static void load_default_gcodes_to_config(DynamicPrintConfig &config, Preset::Type type)
{
    if (config.size() == 0)
        return;
    if (type == Preset::TYPE_PRINTER) {
        for (const char *key : {"change_filament_gcode", "layer_change_gcode", "machine_end_gcode", "machine_pause_gcode",
                                "machine_start_gcode", "template_custom_gcode", "printing_by_object_gcode",
                                "before_layer_change_gcode", "time_lapse_gcode", "wrapping_detection_gcode"})
            config.option<ConfigOptionString>(key, true);
    } else if (type == Preset::TYPE_FILAMENT) {
        for (const char *key : {"filament_start_gcode", "filament_end_gcode"}) {
            std::vector<std::string> &values = config.option<ConfigOptionStrings>(key, true)->values;
            if (values.empty())
                values.resize(1, std::string());
        }
    }
}

// CLI::run, update_full_config() with update_all = true (a new preset replaces every key)
static void update_full_config(DynamicPrintConfig &full_config, const DynamicPrintConfig &config)
{
    for (const t_config_option_key &opt_key : config.keys()) {
        const ConfigOption *source_opt = config.option(opt_key);
        if (opt_key == "compatible_prints" || opt_key == "compatible_printers" || opt_key == "model_id" || opt_key == "inherits" ||
            opt_key == "dev_model_name" || opt_key == "name" || opt_key == "from" || opt_key == "type" || opt_key == "version" ||
            opt_key == "setting_id" || opt_key == "instantiation")
            continue;
        ConfigOption *dest_opt = full_config.option(opt_key, true);
        if (dest_opt == nullptr)
            throw Slic3r::RuntimeError("can not create option " + opt_key);
        dest_opt->set(source_opt);
    }
}

// CLI::run, nozzle_volume_types_per_nozzle()
static std::vector<NozzleVolumeType> nozzle_volume_types_per_nozzle(const DynamicPrintConfig &config, int nozzle_count)
{
    const auto *types = config.option<ConfigOptionEnumsGeneric>("nozzle_volume_type");
    if (types == nullptr || types->values.empty())
        types = config.option<ConfigOptionEnumsGeneric>("default_nozzle_volume_type");
    std::vector<NozzleVolumeType> result(nozzle_count, nvtStandard);
    if (types != nullptr && !types->values.empty())
        for (int index = 0; index < nozzle_count; index++)
            result[index] = static_cast<NozzleVolumeType>(types->get_at(index));
    return result;
}

PresetFile load_config_file(const std::string &file)
{
    PresetFile p;
    std::map<std::string, std::string> key_values;
    std::string reason;
    p.config.load_from_json(file, config_substitution_rule, key_values, reason);
    if (!reason.empty())
        throw Slic3r::RuntimeError(file + ": " + reason);
    p.name = key_values[BBL_JSON_KEY_NAME];
    p.from = key_values[BBL_JSON_KEY_FROM];
    if (p.from != "system" && p.from != "User" && p.from != "user")
        throw Slic3r::RuntimeError(file + ": unsupported \"from\": " + p.from);
    auto type_iter = key_values.find(BBL_JSON_KEY_TYPE);
    if (type_iter == key_values.end())
        throw Slic3r::RuntimeError(file + ": no \"type\"");
    p.type = type_iter->second;

    // CLI::run, resolve_preset(): a system preset is resolved from its own vendor tree.
    const auto *inherits = p.config.option<ConfigOptionString>(BBL_JSON_KEY_INHERITS);
    if (inherits != nullptr && !inherits->value.empty()) {
        if (p.from != "system")
            throw Slic3r::RuntimeError(file + ": user presets must be self-contained (no \"inherits\")");
        Preset::Type type = p.type == "process" ? Preset::TYPE_PRINT : p.type == "filament" ? Preset::TYPE_FILAMENT :
                            p.type == "machine" ? Preset::TYPE_PRINTER : Preset::TYPE_INVALID;
        if (type == Preset::TYPE_INVALID)
            throw Slic3r::RuntimeError(file + ": unknown type " + p.type);
        PresetBundle resolver;
        std::string error;
        if (!resolver.resolve_preset_config(p.config, type, file, config_substitution_rule, error, true))
            throw Slic3r::RuntimeError(file + ": can not resolve preset: " + error);
    }
    if (p.type == "filament") {
        auto it = key_values.find(BBL_JSON_KEY_FILAMENT_ID);
        if (it != key_values.end())
            p.filament_id = it->second;
    } else if (p.type != "machine" && p.type != "process")
        throw Slic3r::RuntimeError(file + ": unknown config type " + p.type);
    if (p.from == "User" || p.from == "user")
        p.inherits = p.config.option<ConfigOptionString>("inherits", true)->value;
    p.config.normalize_fdm();
    return p;
}

// GUI/Plater.cpp, get_min_flush_volumes() (without its log lines)
static std::vector<int> get_min_flush_volumes(const DynamicPrintConfig &full_config, size_t nozzle_id)
{
    std::vector<int>extra_flush_volumes;
    //const auto& full_config = wxGetApp().preset_bundle->full_config();
    //auto& printer_config = wxGetApp().preset_bundle->printers.get_edited_preset().config;

    const ConfigOptionFloatsNullable* nozzle_volume_opt = full_config.option<ConfigOptionFloatsNullable>("nozzle_volume");
    int nozzle_volume_val = nozzle_volume_opt ? (int)nozzle_volume_opt->get_at(nozzle_id) : 0;

    const ConfigOptionInt* enable_long_retraction_when_cut_opt = full_config.option<ConfigOptionInt>("enable_long_retraction_when_cut");
    int machine_enabled_level = 0;
    if (enable_long_retraction_when_cut_opt) {
        machine_enabled_level = enable_long_retraction_when_cut_opt->value;
    }
    const ConfigOptionBools* long_retractions_when_cut_opt = full_config.option<ConfigOptionBools>("long_retractions_when_cut");
    bool machine_activated = false;
    if (long_retractions_when_cut_opt) {
        machine_activated = long_retractions_when_cut_opt->values[nozzle_id] == 1;
    }

    size_t filament_size = full_config.option<ConfigOptionFloats>("filament_diameter")->values.size();
    std::vector<double> filament_retraction_distance_when_cut(filament_size, 18.0f), printer_retraction_distance_when_cut(filament_size, 18.0f);
    std::vector<unsigned char> filament_long_retractions_when_cut(filament_size, 0);
    const ConfigOptionFloats* filament_retraction_distances_when_cut_opt = full_config.option<ConfigOptionFloats>("filament_retraction_distances_when_cut");
    if (filament_retraction_distances_when_cut_opt) {
        filament_retraction_distance_when_cut = filament_retraction_distances_when_cut_opt->values;
    }

    const ConfigOptionFloats* printer_retraction_distance_when_cut_opt = full_config.option<ConfigOptionFloats>("retraction_distances_when_cut");
    if (printer_retraction_distance_when_cut_opt) {
        printer_retraction_distance_when_cut = printer_retraction_distance_when_cut_opt->values;
    }

    const ConfigOptionBools* filament_long_retractions_when_cut_opt = full_config.option<ConfigOptionBools>("filament_long_retractions_when_cut");
    if (filament_long_retractions_when_cut_opt) {
        filament_long_retractions_when_cut = filament_long_retractions_when_cut_opt->values;
    }
    // A standalone preset that omits either key leaves it shorter than the filament list; the rest follow
    // the first filament, as get_at() reads them when slicing.
    filament_retraction_distance_when_cut.resize(filament_size, filament_retraction_distance_when_cut.empty() ? 18.0 : filament_retraction_distance_when_cut.front());
    filament_long_retractions_when_cut.resize(filament_size, filament_long_retractions_when_cut.empty() ? 0 : filament_long_retractions_when_cut.front());

    for (size_t idx = 0; idx < filament_size; ++idx) {
        int extra_flush_volume = nozzle_volume_val;
        int retract_length = machine_enabled_level && machine_activated ? printer_retraction_distance_when_cut[nozzle_id] : 0;

        unsigned char filament_activated = filament_long_retractions_when_cut[idx];
        double filament_retract_length = filament_retraction_distance_when_cut[idx];

        if (filament_activated == 0)
            retract_length = 0;
        else if (filament_activated == 1 && machine_enabled_level == LongRectrationLevel::EnableFilament) {
            if (!std::isnan(filament_retract_length))
                retract_length = (int)filament_retraction_distance_when_cut[idx];
            else
                retract_length = printer_retraction_distance_when_cut[nozzle_id];
        }

        extra_flush_volume -= PI * 1.75 * 1.75 / 4 * retract_length;
        extra_flush_volumes.emplace_back(extra_flush_volume);
    }
    return extra_flush_volumes;
}

// GUI/BitmapCache.cpp, parse_color4()
static bool parse_color4(const std::string &scolor, unsigned char *rgba_out)
{
    auto hex_digit_to_int = [](const char c) {
        return (c >= '0' && c <= '9') ? int(c - '0') : (c >= 'A' && c <= 'F') ? int(c - 'A') + 10 : (c >= 'a' && c <= 'f') ? int(c - 'a') + 10 : -1;
    };
    rgba_out[0] = rgba_out[1] = rgba_out[2] = 0; rgba_out[3] = 255;
    if ((scolor.size() != 7 && scolor.size() != 9) || scolor.front() != '#')
        return false;
    const char *c = scolor.data() + 1;
    for (size_t i = 0; i < scolor.size() / 2; ++i) {
        int digit1 = hex_digit_to_int(*c++);
        int digit2 = hex_digit_to_int(*c++);
        if (digit1 == -1 || digit2 == -1)
            return false;
        rgba_out[i] = (unsigned char) (digit1 * 16 + digit2);
    }
    return true;
}

DynamicPrintConfig assemble_config(PresetFile machine, PresetFile process, std::vector<PresetFile> filaments, const DynamicPrintConfig &cli_options)
{
    if (machine.type != "machine" || process.type != "process" || filaments.empty() ||
        std::any_of(filaments.begin(), filaments.end(), [](const PresetFile &f) { return f.type != "filament"; }))
        throw Slic3r::RuntimeError("need one machine, one process and at least one filament preset");
    // CLI::run: m_extra_config = flags set at start-up plus the settings given on the command line.
    DynamicPrintConfig m_extra_config;
    m_extra_config.set_key_value("has_filament_switcher", new ConfigOptionBool(false));
    m_extra_config.set_key_value("enable_filament_dynamic_map", new ConfigOptionBool(false));
    m_extra_config.apply(cli_options, true);
    m_extra_config.normalize_fdm();

    const int filament_count = int(filaments.size());
    DynamicPrintConfig m_print_config;   // an STL brings no settings of its own

    // CLI::run, load_configs loop
    machine.config.set("printer_settings_id", machine.name, true);
    const bool        new_printer_config_is_system = machine.from == "system";
    const std::string new_printer_system_name      = new_printer_config_is_system ? machine.name : machine.inherits;
    process.config.set("print_settings_id", process.name, true);
    const bool new_process_config_is_system = process.from == "system";
    std::vector<std::string> new_print_compatible_printers = process.config.option<ConfigOptionStrings>("compatible_printers", true)->values;
    std::string different_process_setting;
    if (const auto *diff = process.config.option<ConfigOptionStrings>("different_settings_to_system"); diff && !diff->values.empty())
        different_process_setting = diff->values[0];

    // CLI::run, printer: different_settings / inherits_group / update_full_config
    std::vector<std::string> &different_settings = m_print_config.option<ConfigOptionStrings>("different_settings_to_system", true)->values;
    std::vector<std::string> &inherits_group     = m_print_config.option<ConfigOptionStrings>("inherits_group", true)->values;
    inherits_group.resize(filament_count + 2, std::string());
    different_settings.resize(filament_count + 2, std::string());
    if (!different_process_setting.empty())
        different_settings[0] = different_process_setting;
    // A user printer preset's difference to its system preset would need Orca's full preset bundle; the
    // Mini-Slicer ships system printer presets only, where it is empty.
    different_settings[filament_count + 1] = std::string();
    inherits_group[filament_count + 1]     = new_printer_config_is_system ? std::string() : new_printer_system_name;
    load_default_gcodes_to_config(machine.config, Preset::TYPE_PRINTER);
    update_full_config(m_print_config, machine.config);

    const int new_extruder_count = int(m_print_config.option<ConfigOptionFloats>("nozzle_diameter", true)->values.size());
    if (filament_count < new_extruder_count)
        throw Slic3r::RuntimeError("need one filament preset per extruder");
    const std::vector<std::string> new_printer_extruder_variants = m_print_config.option<ConfigOptionStrings>("printer_extruder_variant", true)->values;
    const int new_printer_variant_count = int(new_printer_extruder_variants.size());

    // CLI::run, process
    {
        std::vector<std::string> &print_compatible_printers = m_print_config.option<ConfigOptionStrings>("print_compatible_printers", true)->values;
        if (!different_process_setting.empty())
            different_settings[0] = different_process_setting;
        else
            different_settings[0] = std::string(); // system preset, or a self-contained user preset
        inherits_group[0] = new_process_config_is_system ? std::string() : process.inherits;
        print_compatible_printers = std::move(new_print_compatible_printers);
        load_default_gcodes_to_config(process.config, Preset::TYPE_PRINT);
        update_full_config(m_print_config, process.config);
    }

    // CLI::run, nozzle volume types and extruder variants
    std::vector<NozzleVolumeType> new_nozzle_volume_type = nozzle_volume_types_per_nozzle(m_print_config, new_extruder_count);
    {
        auto *cli_nozzle_volume_type = m_extra_config.option<ConfigOptionEnumsGeneric>("nozzle_volume_type");
        const bool cli_has = cli_nozzle_volume_type != nullptr && !cli_nozzle_volume_type->values.empty();
        new_nozzle_volume_type = nozzle_volume_types_per_nozzle(cli_has ? m_extra_config : m_print_config, new_extruder_count);
        std::vector<int> &project_nozzle_volume_type = m_print_config.option<ConfigOptionEnumsGeneric>("nozzle_volume_type", true)->values;
        project_nozzle_volume_type.assign(new_nozzle_volume_type.begin(), new_nozzle_volume_type.end());
        if (cli_nozzle_volume_type != nullptr)
            cli_nozzle_volume_type->values = project_nozzle_volume_type;
    }

    // CLI::run, filaments (all loaded from files, nothing from a project)
    {
        std::vector<int> old_start_indice(filament_count, 0), old_variant_counts(filament_count, 0), new_variant_counts;
        ConfigOptionInts *filament_self_index_opt = m_print_config.option<ConfigOptionInts>("filament_self_index");
        bool need_regenerate_self_index = filament_self_index_opt == nullptr;
        if (filament_self_index_opt) {
            int max_self_index = 0, min_self_index = 1;
            for (int v : filament_self_index_opt->values) {
                max_self_index = std::max(max_self_index, v);
                min_self_index = std::min(min_self_index, v);
            }
            if (max_self_index > filament_count || min_self_index < 1 || max_self_index < filament_count ||
                (int) filament_self_index_opt->values.size() < filament_count)
                need_regenerate_self_index = true;
        }
        if (need_regenerate_self_index) {
            filament_self_index_opt = m_print_config.option<ConfigOptionInts>("filament_self_index", true);
            std::vector<int> &filament_self_indice = filament_self_index_opt->values;
            filament_self_indice.resize(filament_count);
            for (int index = 0; index < filament_count; index++)
                filament_self_indice[index] = index + 1;
        }
        std::vector<int> old_self_indice = filament_self_index_opt->values;
        int k = -1, current_filament = 0;
        for (size_t i = 0; i < old_self_indice.size(); i++) {
            if (old_self_indice[i] > current_filament) {
                current_filament = old_self_indice[i];
                old_start_indice[++k] = int(i);
                old_variant_counts[k] = 1;
            } else
                old_variant_counts[k] = old_variant_counts[k] + 1;
        }
        new_variant_counts = old_variant_counts;

        for (const PresetFile &filament : filaments)
            for (const std::string &opt_key : filament_options_with_variant)
                if (opt_key != "filament_extruder_variant" && filament.config.has(opt_key))
                    m_print_config.option(opt_key, true);
        normalize_filament_values_to_variants(m_print_config);

        for (int index = 0; index < filament_count; index++) {
        DynamicPrintConfig &config         = filaments[index].config;
        const int           filament_index = index + 1;
        std::string filament_different_settings; // cli_different_settings(): empty for a system filament
        load_default_gcodes_to_config(config, Preset::TYPE_FILAMENT);
        {
            auto *opt_filament_settings = static_cast<ConfigOptionStrings *>(m_print_config.option("filament_settings_id", true));
            ConfigOptionString filament_name_setting(filaments[index].name);
            if (opt_filament_settings->size() < size_t(filament_count))
                opt_filament_settings->resize(filament_count, &filament_name_setting);
            opt_filament_settings->set_at(&filament_name_setting, filament_index - 1, 0);
            config.erase("filament_settings_id");
            different_settings[filament_index] = filament_different_settings;
            inherits_group[filament_index]     = filaments[index].inherits;
        }
        {
            auto *opt_filament_ids = static_cast<ConfigOptionStrings *>(m_print_config.option("filament_ids", true));
            ConfigOptionString filament_id_setting(filaments[index].filament_id);
            if (opt_filament_ids->size() < size_t(filament_count))
                opt_filament_ids->resize(filament_count, &filament_id_setting);
            opt_filament_ids->set_at(&filament_id_setting, filament_index - 1, 0);
        }
        ConfigOptionStrings *curr_variant_opt = m_print_config.option<ConfigOptionStrings>("filament_extruder_variant");
        if (!curr_variant_opt) {
            curr_variant_opt = m_print_config.option<ConfigOptionStrings>("filament_extruder_variant", true);
            curr_variant_opt->values.resize(filament_count, get_extruder_variant_string(etDirectDrive, nvtStandard));
        }
        if ((int) curr_variant_opt->values.size() < filament_count)
            curr_variant_opt->values.resize(filament_count, get_extruder_variant_string(etDirectDrive, nvtStandard));
        const ConfigOptionStrings *new_variant_opt = dynamic_cast<const ConfigOptionStrings *>(config.option("filament_extruder_variant", true));
        const int new_variant_count = int(new_variant_opt->size()), old_variant_count = old_variant_counts[filament_index - 1];
        std::vector<int> new_variant_indice(new_variant_count, -1);
        for (int i = 0; i < new_variant_count; i++)
            for (int j = old_start_indice[filament_index - 1];
                 j < old_start_indice[filament_index - 1] + old_variant_count && j < (int) curr_variant_opt->values.size(); j++)
                if (curr_variant_opt->values[j] == new_variant_opt->values[i]) {
                    new_variant_indice[i] = j;
                    break;
                }

        for (const t_config_option_key &opt_key : config.keys()) {
            const ConfigOption *source_opt = config.option(opt_key);
            if (source_opt->is_scalar()) {
                if (opt_key == "compatible_printers_condition") {
                    auto *opt_vec_dst = static_cast<ConfigOptionStrings *>(m_print_config.option("compatible_machine_expression_group", true));
                    if (opt_vec_dst->size() == 0) {
                        ConfigOptionString empty;
                        opt_vec_dst->resize(filament_count + 2, &empty);
                    }
                    opt_vec_dst->set_at(source_opt, filament_index, 0);
                } else if (opt_key == "compatible_prints_condition") {
                    auto *opt_vec_dst = static_cast<ConfigOptionStrings *>(m_print_config.option("compatible_process_expression_group", true));
                    if (opt_vec_dst->size() == 0) {
                        ConfigOptionString empty;
                        opt_vec_dst->resize(filament_count, &empty);
                    }
                    opt_vec_dst->set_at(source_opt, filament_index - 1, 0);
                }
                continue;
            }
            if (opt_key == "compatible_prints" || opt_key == "compatible_printers" || opt_key == "model_id" || opt_key == "dev_model_name" ||
                opt_key == "filament_settings_id")
                continue;
            if (filament_dev_options.find(opt_key) != filament_dev_options.end())
                continue;
            ConfigOption *opt = m_print_config.option(opt_key, true);
            auto *opt_vec_dst = static_cast<ConfigOptionVectorBase *>(opt);
            const auto *opt_vec_src = static_cast<const ConfigOptionVectorBase *>(source_opt);
            if (filament_options_with_variant.find(opt_key) != filament_options_with_variant.end()) {
                std::vector<int> temp_variant_indice(new_variant_count, -1);
                if (opt_vec_src->size() > 0 && opt_vec_dst->size() < size_t(old_start_indice[filament_index - 1] + old_variant_count))
                    opt_vec_dst->resize(size_t(old_start_indice[filament_index - 1] + old_variant_count), opt_vec_src);
                opt_vec_dst->set_with_restore_2(opt_vec_src, temp_variant_indice, old_start_indice[filament_index - 1], old_variant_count, true);
                if (opt_key == "filament_extruder_variant")
                    new_variant_counts[filament_index - 1] = int(opt_vec_src->size());
            } else
                opt_vec_dst->set_at(opt_vec_src, filament_index - 1, 0);
        }
        const int old_start = old_start_indice[filament_index - 1];
        std::vector<int> kept_variant_indice = new_variant_indice;
        for (int &i : kept_variant_indice)
            if (i < 0)
                i = old_start;
        for (const std::string &opt_key : filament_options_with_variant) {
            if (config.has(opt_key))
                continue;
            auto *opt_vec_dst = dynamic_cast<ConfigOptionVectorBase *>(m_print_config.option(opt_key));
            if (opt_vec_dst == nullptr || opt_vec_dst->size() < size_t(old_start + old_variant_count))
                continue;
            std::unique_ptr<ConfigOption> old_values(opt_vec_dst->clone());
            opt_vec_dst->set_with_restore_2(static_cast<ConfigOptionVectorBase *>(old_values.get()), kept_variant_indice, old_start,
                                            old_variant_count, true);
        }
        // CLI::run, "update the old index"
        if (old_variant_count != new_variant_count)
            for (int i = index + 1; i < filament_count; i++)
                old_start_indice[i] += new_variant_count - old_variant_count;
        }
        std::vector<const DynamicPrintConfig *> filament_configs;
        for (const PresetFile &filament : filaments)
            filament_configs.push_back(&filament.config);
        set_filament_dev_options(m_print_config, filament_configs);
        if (m_print_config.option<ConfigOptionStrings>("filament_extruder_variant")) {
            std::vector<int> &filament_self_indice = m_print_config.option<ConfigOptionInts>("filament_self_index", true)->values;
            int index_size = int(m_print_config.option<ConfigOptionStrings>("filament_extruder_variant")->size());
            filament_self_indice.resize(index_size, 1);
            int kk = 0;
            for (int i = 0; i < filament_count; i++)
                for (int j = 0; j < new_variant_counts[i]; j++)
                    filament_self_indice[kk++] = i + 1;
        }
    }

    // CLI::run, filament colours (command line) and flushing volumes
    {
        ConfigOptionStrings *project_filament_colors_option = m_print_config.option<ConfigOptionStrings>("filament_colour");
        if (!project_filament_colors_option || project_filament_colors_option->values.size() < size_t(filament_count)) {
            project_filament_colors_option = m_print_config.option<ConfigOptionStrings>("filament_colour", true);
            project_filament_colors_option->values.resize(filament_count, "#FFFFFF");
        }
        std::vector<std::string> &project_filament_colors = project_filament_colors_option->values;
        if (const auto *selected = m_extra_config.option<ConfigOptionStrings>("filament_colour")) {
            for (size_t index = 0; index < project_filament_colors.size() && index < selected->values.size(); index++)
                if (!selected->values[index].empty())
                    project_filament_colors[index] = selected->values[index];
            m_extra_config.erase("filament_colour");
        }
        const size_t project_filament_count = project_filament_colors.size();
        if (project_filament_count != size_t(filament_count))
            throw Slic3r::RuntimeError("unexpected number of filament colours");
        auto *filament_diameter = static_cast<ConfigOptionVectorBase *>(m_print_config.option("filament_diameter", true));
        if (filament_diameter->size() < project_filament_count)
            filament_diameter->resize(project_filament_count);
        ConfigOptionBools *filament_is_support = m_print_config.option<ConfigOptionBools>("filament_is_support", true);
        if (filament_is_support->size() < project_filament_count)
            filament_is_support->values.resize(project_filament_count, false);
        const std::vector<int> min_flush_volumes = get_min_flush_volumes(m_print_config, 0);
        std::vector<double> &flush_vol_matrix = m_print_config.option<ConfigOptionFloats>("flush_volumes_matrix", true)->values;
        flush_vol_matrix.resize(project_filament_count * project_filament_count * new_extruder_count, 0.f);
        std::vector<double> &flush_multipliers = m_print_config.option<ConfigOptionFloats>("flush_multiplier", true)->values;
        flush_multipliers.resize(new_extruder_count, 1.f);
        std::vector<int> nozzle_flush_dataset(new_extruder_count, 0);
        {
            std::vector<int> nozzle_flush_dataset_full = m_print_config.option<ConfigOptionIntsNullable>("nozzle_flush_dataset", true)->values;
            nozzle_flush_dataset_full.resize(m_print_config.has("printer_extruder_variant") ? new_printer_variant_count : 1, 0);
            std::vector<int> extruders(new_extruder_count, int(ExtruderType::etDirectDrive));
            if (m_print_config.has("extruder_type"))
                extruders = m_print_config.option<ConfigOptionEnumsGeneric>("extruder_type")->values;
            for (int eidx = 0; eidx < new_extruder_count; ++eidx) {
                int index = 0;
                if (m_print_config.has("printer_extruder_id") && m_print_config.has("printer_extruder_variant"))
                    index = m_print_config.get_index_for_extruder(eidx + 1, "printer_extruder_id",
                                                                  ExtruderType(extruders[size_t(eidx) < extruders.size() ? eidx : 0]),
                                                                  new_nozzle_volume_type[eidx], "printer_extruder_variant");
                nozzle_flush_dataset[eidx] = nozzle_flush_dataset_full[index];
            }
        }
        for (int nozzle_id = 0; nozzle_id < new_extruder_count; ++nozzle_id) {
            std::vector<double> flush_vol_mtx = get_flush_volumes_matrix(flush_vol_matrix, nozzle_id, new_extruder_count);
            for (size_t from_idx = 0; from_idx < project_filament_count; from_idx++) {
                unsigned char from_rgb[4] = {};
                parse_color4(project_filament_colors[from_idx], from_rgb);
                const bool is_from_support = filament_is_support->get_at(from_idx);
                for (size_t to_idx = 0; to_idx < project_filament_count; to_idx++) {
                    int flushing_volume = 0;
                    if (from_idx != to_idx) {
                        if (filament_is_support->get_at(to_idx))
                            flushing_volume = Slic3r::g_flush_volume_to_support;
                        else {
                            unsigned char to_rgb[4] = {};
                            parse_color4(project_filament_colors[to_idx], to_rgb);
                            Slic3r::FlushVolCalculator calculator(min_flush_volumes[from_idx], Slic3r::g_max_flush_volume, nozzle_flush_dataset[nozzle_id]);
                            flushing_volume = calculator.calc_flush_vol(from_rgb[3], from_rgb[0], from_rgb[1], from_rgb[2], to_rgb[3], to_rgb[0], to_rgb[1], to_rgb[2]);
                            if (is_from_support)
                                flushing_volume = std::max(Slic3r::g_min_flush_volume_from_support, flushing_volume);
                        }
                    }
                    flush_vol_mtx[project_filament_count * from_idx + to_idx] = flushing_volume;
                }
            }
            set_flush_volumes_matrix(flush_vol_matrix, flush_vol_mtx, nozzle_id, new_extruder_count);
        }
    }

    // CLI::run, settings from the command line, recorded in different_settings_to_system
    {
        std::map<std::string, std::unique_ptr<ConfigOption>> cli_override_before;
        for (const std::string &key : cli_options.keys()) {
            if (!m_extra_config.has(key))
                continue;
            const ConfigOption *loaded = m_print_config.option(key);
            cli_override_before[key].reset(loaded != nullptr ? loaded->clone() : nullptr);
        }
        m_print_config.apply(m_extra_config, true);
        if (!cli_override_before.empty()) {
            std::vector<std::string> &columns = m_print_config.option<ConfigOptionStrings>("different_settings_to_system", true)->values;
            auto owned_by = [](const std::vector<std::string> &options, const std::string &key) {
                return std::find(options.begin(), options.end(), key) != options.end();
            };
            auto add_to_column = [&columns](size_t index, const std::string &key) {
                std::vector<std::string> keys;
                Slic3r::unescape_strings_cstyle(columns[index], keys);
                if (std::find(keys.begin(), keys.end(), key) == keys.end()) {
                    keys.push_back(key);
                    columns[index] = Slic3r::escape_strings_cstyle(keys);
                }
            };
            auto same_value = [](const ConfigOption *a, const ConfigOption *b) {
                if (a == nullptr || b == nullptr)
                    return false;
                const auto *va = dynamic_cast<const ConfigOptionVectorBase *>(a);
                const auto *vb = dynamic_cast<const ConfigOptionVectorBase *>(b);
                if (va == nullptr || vb == nullptr)
                    return va == vb && a->serialize() == b->serialize();
                const std::vector<std::string> ea = va->vserialize(), eb = vb->vserialize();
                if (ea.empty() || eb.empty())
                    return ea.empty() && eb.empty();
                for (size_t i = 0; i < std::max(ea.size(), eb.size()); ++i)
                    if (ea[i < ea.size() ? i : 0] != eb[i < eb.size() ? i : 0])
                        return false;
                return true;
            };
            if (columns.size() >= 2)
                for (const auto &[key, before] : cli_override_before) {
                    if (same_value(before.get(), m_print_config.option(key)))
                        continue;
                    if (owned_by(Preset::print_options(), key))
                        add_to_column(0, key);
                    if (owned_by(Preset::filament_options(), key))
                        for (size_t i = 1; i + 1 < columns.size(); ++i)
                            add_to_column(i, key);
                    if (owned_by(Preset::printer_options(), key))
                        add_to_column(columns.size() - 1, key);
                }
        }
    }
    m_print_config.normalize_fdm();
    resize_mixed_filament_metadata(m_print_config, size_t(filament_count), size_t(filament_count));
    m_print_config.option<ConfigOptionEnum<PrinterTechnology>>("printer_technology", true)->value = ptFFF;
    {
        FullPrintConfig fff_print_config;
        fff_print_config.apply(m_print_config, true);
        m_print_config.apply(fff_print_config, true);
        normalize_filament_values_to_variants(m_print_config);
    }
    std::map<std::string, std::string> validity = m_print_config.validate(true);
    if (!validity.empty()) {
        std::string msg = "invalid settings:";
        for (const auto &[k, v] : validity)
            msg += " " + k + ": " + v + ";";
        throw Slic3r::RuntimeError(msg);
    }
    return m_print_config;
}

DynamicPrintConfig plate_config(const DynamicPrintConfig &m_print_config, const DynamicPrintConfig &cli_options, std::vector<std::vector<DynamicPrintConfig>> &extruder_filament_info)
{
    DynamicPrintConfig m_extra_config;
    m_extra_config.set_key_value("has_filament_switcher", new ConfigOptionBool(false));
    m_extra_config.set_key_value("enable_filament_dynamic_map", new ConfigOptionBool(false));
    m_extra_config.apply(cli_options, true);
    m_extra_config.normalize_fdm();
    m_extra_config.erase("filament_colour");      // went into m_print_config, see assemble_config()
    const int filament_count = int(m_print_config.option<ConfigOptionStrings>("filament_colour")->values.size());
    const int new_extruder_count = int(m_print_config.option<ConfigOptionFloats>("nozzle_diameter")->values.size());
    DynamicPrintConfig new_print_config = m_print_config;
    // new_print_config.apply(*part_plate->config()): an STL's plate has no settings of its own
    new_print_config.apply(m_extra_config, true);
    // CLI::run, "set default params for auto map"
    if (new_extruder_count > 1) {
        FilamentMapMode map_mode = fmmAutoForFlush;
        if (const auto *mode = new_print_config.option<ConfigOptionEnum<FilamentMapMode>>("filament_map_mode"))
            map_mode = mode->value;
        if (map_mode < fmmManual) {
            std::vector<std::string> extruder_ams_count(new_extruder_count, "1#0|4#1");
            extruder_filament_info.assign(new_extruder_count, std::vector<DynamicPrintConfig>());
            int color_count = 0;
            const auto *filament_type = dynamic_cast<const ConfigOptionStrings *>(m_print_config.option("filament_type"));
            std::vector<std::string> types = filament_type ? filament_type->vserialize() : std::vector<std::string>{"PLA"};
            for (int e_index = 0; e_index < new_extruder_count; e_index++)
                for (int color_index = 0; color_index < 4; color_index++) {
                    DynamicPrintConfig temp_config;
                    temp_config.option<ConfigOptionStrings>("filament_colour", true)->values = {"#FFFFFFFF"};
                    temp_config.option<ConfigOptionStrings>("filament_type", true)->values = {filament_type ? types[color_count % types.size()] : std::string("PLA")};
                    temp_config.option<ConfigOptionBools>("filament_is_support", true)->values = {0};
                    extruder_filament_info[e_index].push_back(std::move(temp_config));
                    color_count++;
                }
            new_print_config.option<ConfigOptionStrings>("extruder_ams_count", true)->values = extruder_ams_count;
        }
    }
    std::vector<int> &final_filament_maps = new_print_config.option<ConfigOptionInts>("filament_map", true)->values;
    if (final_filament_maps.size() < size_t(filament_count))
        final_filament_maps.resize(filament_count, 1);
    if (new_extruder_count == 1)
        for (int index = 0; index < filament_count; index++)
            final_filament_maps[index] = 1;
    if (!new_print_config.has("nozzle_volume_type")) {
        ConfigOptionEnumsGeneric *opt = new_print_config.option<ConfigOptionEnumsGeneric>("nozzle_volume_type", true);
        opt->values.resize(new_extruder_count, nvtStandard);
    }
    return new_print_config;
}

} // namespace minislicer
