// See cli_config.hpp. Comments "CLI::run: ..." name the place in OrcaSlicer 2.5.3 src/OrcaSlicer.cpp.
#include "cli_config.hpp"

#include "libslic3r/Exception.hpp"
#include "libslic3r/Preset.hpp"
#include "libslic3r/PresetBundle.hpp"
#include "libslic3r/Utils.hpp"

#include <algorithm>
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

DynamicPrintConfig assemble_config(PresetFile machine, PresetFile process, PresetFile filament, const DynamicPrintConfig &cli_options)
{
    if (machine.type != "machine" || process.type != "process" || filament.type != "filament")
        throw Slic3r::RuntimeError("need one machine, one process and one filament preset");
    // CLI::run: m_extra_config = flags set at start-up plus the settings given on the command line.
    DynamicPrintConfig m_extra_config;
    m_extra_config.set_key_value("has_filament_switcher", new ConfigOptionBool(false));
    m_extra_config.set_key_value("enable_filament_dynamic_map", new ConfigOptionBool(false));
    m_extra_config.apply(cli_options, true);
    m_extra_config.normalize_fdm();

    const int filament_count = 1;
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
    const std::string filament_inherit = filament.inherits;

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
    if (new_extruder_count != 1)
        throw Slic3r::RuntimeError("only single-extruder printers are supported");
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

    // CLI::run, filaments (load_filament_count = 1, nothing from a project)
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

        for (const std::string &opt_key : filament_options_with_variant)
            if (opt_key != "filament_extruder_variant" && filament.config.has(opt_key))
                m_print_config.option(opt_key, true);
        normalize_filament_values_to_variants(m_print_config);

        DynamicPrintConfig &config         = filament.config;
        const int           filament_index = 1;
        std::string filament_different_settings; // cli_different_settings(): empty for a system filament
        load_default_gcodes_to_config(config, Preset::TYPE_FILAMENT);
        {
            auto *opt_filament_settings = static_cast<ConfigOptionStrings *>(m_print_config.option("filament_settings_id", true));
            ConfigOptionString filament_name_setting(filament.name);
            if (opt_filament_settings->size() < size_t(filament_count))
                opt_filament_settings->resize(filament_count, &filament_name_setting);
            opt_filament_settings->set_at(&filament_name_setting, filament_index - 1, 0);
            config.erase("filament_settings_id");
            different_settings[filament_index] = filament_different_settings;
            inherits_group[filament_index]     = filament_inherit;
        }
        {
            auto *opt_filament_ids = static_cast<ConfigOptionStrings *>(m_print_config.option("filament_ids", true));
            ConfigOptionString filament_id_setting(filament.filament_id);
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
        std::vector<const DynamicPrintConfig *> filament_configs{&filament.config};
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

    // CLI::run, filament colours and flushing volumes. With one filament the matrix is a single 0.
    {
        ConfigOptionStrings *project_filament_colors_option = m_print_config.option<ConfigOptionStrings>("filament_colour");
        if (!project_filament_colors_option || project_filament_colors_option->values.size() < size_t(filament_count)) {
            project_filament_colors_option = m_print_config.option<ConfigOptionStrings>("filament_colour", true);
            project_filament_colors_option->values.resize(filament_count, "#FFFFFF");
        }
        const size_t project_filament_count = project_filament_colors_option->values.size();
        if (project_filament_count != size_t(filament_count))
            throw Slic3r::RuntimeError("unexpected number of filament colours");
        auto *filament_diameter = static_cast<ConfigOptionVectorBase *>(m_print_config.option("filament_diameter", true));
        if (filament_diameter->size() < project_filament_count)
            filament_diameter->resize(project_filament_count);
        ConfigOptionBools *filament_is_support = m_print_config.option<ConfigOptionBools>("filament_is_support", true);
        if (filament_is_support->size() < project_filament_count)
            filament_is_support->values.resize(project_filament_count, false);
        std::vector<double> &flush_vol_matrix = m_print_config.option<ConfigOptionFloats>("flush_volumes_matrix", true)->values;
        flush_vol_matrix.resize(project_filament_count * project_filament_count * new_extruder_count, 0.f);
        std::vector<double> &flush_multipliers = m_print_config.option<ConfigOptionFloats>("flush_multiplier", true)->values;
        flush_multipliers.resize(new_extruder_count, 1.f);
        flush_vol_matrix.assign(flush_vol_matrix.size(), 0.); // from_idx == to_idx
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
    (void) new_printer_variant_count;
    return m_print_config;
}

DynamicPrintConfig plate_config(const DynamicPrintConfig &m_print_config, const DynamicPrintConfig &cli_options)
{
    DynamicPrintConfig m_extra_config;
    m_extra_config.set_key_value("has_filament_switcher", new ConfigOptionBool(false));
    m_extra_config.set_key_value("enable_filament_dynamic_map", new ConfigOptionBool(false));
    m_extra_config.apply(cli_options, true);
    m_extra_config.normalize_fdm();
    const int filament_count = 1, new_extruder_count = 1;
    DynamicPrintConfig new_print_config = m_print_config;
    // new_print_config.apply(*part_plate->config()): an STL's plate has no settings of its own
    new_print_config.apply(m_extra_config, true);
    std::vector<int> &final_filament_maps = new_print_config.option<ConfigOptionInts>("filament_map", true)->values;
    if (final_filament_maps.size() < size_t(filament_count))
        final_filament_maps.resize(filament_count, 1);
    for (int index = 0; index < filament_count; index++)
        final_filament_maps[index] = 1;
    if (!new_print_config.has("nozzle_volume_type")) {
        ConfigOptionEnumsGeneric *opt = new_print_config.option<ConfigOptionEnumsGeneric>("nozzle_volume_type", true);
        opt->values.resize(new_extruder_count, nvtStandard);
    }
    return new_print_config;
}

} // namespace minislicer
