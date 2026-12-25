// See plate.hpp. Comments name the place in OrcaSlicer 2.5.3.
#include "plate.hpp"

#include "libslic3r/Arrange.hpp"
#include "libslic3r/BuildVolume.hpp"
#include "libslic3r/ClipperUtils.hpp"
#include "libslic3r/Exception.hpp"
#include "libslic3r/FilamentMixer.hpp"
#include "libslic3r/GCode/WipeTowerEstimate.hpp"
#include "libslic3r/Geometry.hpp"
#include "libslic3r/ModelArrange.hpp"

#include <algorithm>
#include <limits>
#include <optional>

using namespace Slic3r;
using namespace Slic3r::arrangement;

namespace minislicer {

static const float WIPE_TOWER_DEFAULT_X_POS = 165.f, WIPE_TOWER_DEFAULT_Y_POS = 250.f;       // PartPlate.cpp
static const float I3_WIPE_TOWER_DEFAULT_X_POS = 0.f, I3_WIPE_TOWER_DEFAULT_Y_POS = 250.f;
static const int   MAX_PLATE_COUNT = 36;                                                     // PartPlate.hpp

static BoundingBoxf bed_box(const DynamicPrintConfig &config)
{
    return get_extents(config.option<ConfigOptionPoints>("printable_area")->values);
}

// PartPlateList::reload_all_objects(): an instance belongs to the plate if their boxes touch
static bool on_plate(const ModelObject &object, int instance, const DynamicPrintConfig &config)
{
    const BoundingBoxf  bed = bed_box(config);
    const BoundingBoxf3 plate(Vec3d(bed.min.x(), bed.min.y(), 0.), Vec3d(bed.max.x(), bed.max.y(), config.opt_float("printable_height")));
    BoundingBoxf3       box = object.instance_convex_hull_bounding_box(instance);
    return object.instances[instance]->printable && box.min.x() < plate.max.x() && box.max.x() > plate.min.x() &&
           box.min.y() < plate.max.y() && box.max.y() > plate.min.y();
}

// PartPlate::get_extruders_under_cli() / get_extruders(): the filaments (from 1) the plate prints with
static std::vector<int> plate_filaments(const Model &model, const DynamicPrintConfig &config)
{
    std::vector<int> out;
    const int count = int(config.option<ConfigOptionStrings>("filament_colour")->values.size());
    // "The slicer prints ... filament id past the last slot with filament 1."
    auto printed = [count](int id) { return id <= count ? id : 1; };
    auto global  = [&config, &printed](const char *key) { const ConfigOption *o = config.option(key); return o ? printed(o->getInt()) : 0; };
    auto own     = [](const ModelConfig &c, const char *key) { const ConfigOption *o = c.option(key); return o ? o->getInt() : 0; };
    auto add     = [&out, &printed](int id) { if (id > 0) out.push_back(printed(id)); };
    static const char *features[] = {"outer_wall_filament_id", "inner_wall_filament_id", "sparse_infill_filament_id",
                                     "internal_solid_filament_id", "top_surface_filament_id", "bottom_surface_filament_id"};
    int glb[6];
    for (int i = 0; i < 6; i++) glb[i] = global(features[i]);
    if (glb[0] == 0) glb[0] = glb[1];
    if (glb[1] == 0) glb[1] = glb[0];
    const bool glb_support = config.opt_bool("enable_support") || config.opt_int("raft_layers") > 0;
    for (const ModelObject *object : model.objects)
        for (int inst = 0; inst < int(object->instances.size()); inst++) {
            if (!on_plate(*object, inst, config)) continue;
            // append_volume_and_layer_range_filaments()
            for (const ModelVolume *mv : object->volumes) {
                std::vector<int> ids = mv->get_extruders();
                if (const int own_id = mv->extruder_id(); own_id > count)
                    std::replace(ids.begin(), ids.end(), own_id, 1);
                out.insert(out.end(), ids.begin(), ids.end());
                if (mv->is_model_part() || mv->is_modifier())
                    for (const char *key : features) add(own(mv->config, key));
            }
            for (const auto &[range, c] : object->layer_config_ranges) {
                add(own(c, "extruder"));
                for (const char *key : features) add(own(c, key));
            }
            bool support = glb_support;
            const ConfigOption *sup = object->config.option("enable_support"), *raft = object->config.option("raft_layers");
            if (sup != nullptr || raft != nullptr)
                support = (sup != nullptr && sup->getBool()) || (raft != nullptr && raft->getInt() > 0);
            if (support)
                for (const char *key : {"support_interface_filament", "support_filament"}) {
                    const int id = own(object->config, key);
                    add(id != 0 ? id : global(key));
                }
            int obj[6];
            for (int i = 0; i < 6; i++) obj[i] = own(object->config, features[i]);
            if (obj[0] == 0) obj[0] = obj[1];
            if (obj[1] == 0) obj[1] = obj[0];
            for (int i = 0; i < 6; i++) add(obj[i] != 0 ? obj[i] : glb[i]);
        }
    if (auto it = model.plates_custom_gcodes.find(0); it != model.plates_custom_gcodes.end())
        for (const auto &item : it->second.gcodes)
            if (item.type == CustomGCode::Type::ToolChange && item.extruder <= count)
                out.push_back(item.extruder);
    std::sort(out.begin(), out.end());
    out.erase(std::unique(out.begin(), out.end()), out.end());
    return out;
}

// PartPlate::estimate_wipe_tower_footprint(); global_objects (while arranging): Orca has assigned no object to the
// plate yet, so it takes the height of all objects, but only counts filaments: the first at_least ones, not the chosen heads
static WipeTowerFootprint tower_footprint(const Model &model, const DynamicPrintConfig &config, int at_least, bool global_objects)
{
    std::vector<int> ids = global_objects ? std::vector<int>() : plate_filaments(model, config);
    for (int id = 1; int(ids.size()) < at_least; ++id)
        if (std::find(ids.begin(), ids.end(), id) == ids.end())
            ids.push_back(id);
    const ConfigOption *own_opt = config.option("wipe_tower_filament");
    const int           own     = own_opt != nullptr ? own_opt->getInt() : 0;
    if (config.opt_bool("enable_prime_tower") && ids.size() > 1 && own > 0 && std::find(ids.begin(), ids.end(), own) == ids.end())
        ids.push_back(own);
    if (ids.empty())
        return WipeTowerFootprint();
    const double global_layer = config.opt_float("layer_height");
    double       max_height = 0., layer = std::numeric_limits<double>::max();
    for (const ModelObject *object : model.objects) {
        bool any = false;
        for (int inst = 0; inst < int(object->instances.size()); ++inst) {
            if (!global_objects && !on_plate(*object, inst, config)) continue;
            any        = true;
            max_height = std::max(max_height, object->instance_convex_hull_bounding_box(inst, true).size().z());
        }
        if (!any && !global_objects) continue;
        const ConfigOption *l = object->config.option("layer_height");
        layer = std::min(layer, l != nullptr ? l->getFloat() : global_layer);
    }
    if (layer == std::numeric_limits<double>::max())
        layer = global_layer;
    std::vector<unsigned int> slots;
    for (int id : ids)
        if (id > 0) slots.push_back(unsigned(id - 1));
    return Slic3r::estimate_wipe_tower_footprint(config, resolve_wipe_tower_type(config), slots, layer, max_height);
}

// PartPlate::wipe_tower_obstacles()
static Polygons tower_obstacles(const Model &model, const DynamicPrintConfig &config)
{
    Polygons obstacles;
    for (const ModelObject *object : model.objects)
        for (int inst = 0; inst < int(object->instances.size()); ++inst) {
            if (!on_plate(*object, inst, config)) continue;
            Polygon hull = object->convex_hull_2d(object->instances[inst]->get_matrix());
            if (hull.size() < 3) continue;
            auto option_of = [object, &config](const char *key) {
                const ConfigOption *opt = object->config.option(key);
                return opt != nullptr ? opt : config.option(key);
            };
            const ConfigOption *type = option_of("brim_type"), *width = option_of("brim_width");
            const double brim = type != nullptr && width != nullptr && type->getInt() != static_cast<int>(btNoBrim) ? width->getFloat() : 0.;
            append(obstacles, offset(hull, static_cast<float>(scaled(brim + WIPE_TOWER_MARGIN))));
        }
    return obstacles;
}

// PartPlate::estimate_wipe_tower_polygon(); avoid_objects is its "relocation" argument, plate its m_width/m_depth
static ArrangePolygon tower_polygon(const Model &model, const DynamicPrintConfig &config, Vec2f &pos, Vec3d &size, int at_least,
                                    bool global_objects, bool avoid_objects, const Vec2d &plate)
{
    float x = config.option<ConfigOptionFloats>("wipe_tower_x")->get_at(0);
    float y = config.option<ConfigOptionFloats>("wipe_tower_y")->get_at(0);
    const WipeTowerFootprint footprint = tower_footprint(model, config, at_least, global_objects);
    size = Vec3d(footprint.width, footprint.depth, footprint.height);
    const int   plate_width = int(plate.x()), plate_depth = int(plate.y());
    const float w = size(0), depth = size(1);
    float brim = float(footprint.brim_width);
    const BoundingBox outline = get_extents(estimate_wipe_tower_first_layer_outline(config, resolve_wipe_tower_type(config), w, depth, size.z()));
    brim += float(std::max({0., unscaled(outline.max.x()) - w, unscaled(outline.max.y()) - depth, -unscaled(outline.min.x()), -unscaled(outline.min.y())}));
    const float margin = WIPE_TOWER_MARGIN + brim;
    const float x_hi = std::max(margin, float(plate_width) - w - margin), y_hi = std::max(margin, float(plate_depth) - depth - margin);
    const float margin_c = float(WIPE_TOWER_AUTO_MARGIN) + brim;
    float x_lo_c = margin_c, x_hi_c = float(plate_width) - w - margin_c;
    if (x_lo_c > x_hi_c) { x_lo_c = margin; x_hi_c = x_hi; }
    float y_lo_c = margin_c, y_hi_c = float(plate_depth) - depth - margin_c;
    if (y_lo_c > y_hi_c) { y_lo_c = margin; y_hi_c = y_hi; }
    const float tol = 5.f;
    const float saved_x = x, saved_y = y;
    const bool  replace_x = x < margin - tol || x > x_hi + tol, replace_y = y < margin - tol || y > y_hi + tol;
    x = replace_x ? std::clamp(x, x_lo_c, x_hi_c) : std::clamp(x, margin, x_hi);
    y = replace_y ? std::clamp(y, y_lo_c, y_hi_c) : std::clamp(y, margin, y_hi);
    if (avoid_objects && (replace_x || replace_y)) {
        Polygon tower({{scaled(-brim), scaled(-brim)}, {scaled(w + brim), scaled(-brim)},
                       {scaled(w + brim), scaled(depth + brim)}, {scaled(-brim), scaled(depth + brim)}});
        if (const auto *rotation = config.option<ConfigOptionFloat>("wipe_tower_rotation_angle"); rotation != nullptr && rotation->value != 0.)
            tower.rotate(Geometry::deg2rad(rotation->value));
        const Polygons objects = tower_obstacles(model, config);
        const Point    placed(scaled(x), scaled(y));
        if (!nearest_clear_wipe_tower_anchor(BoundingBox(placed, placed), tower, objects, placed)) {
            const Point saved(scaled(saved_x), scaled(saved_y));
            std::optional<Point> clear = nearest_clear_wipe_tower_anchor(
                BoundingBox(Point(scaled(x_lo_c), scaled(y_lo_c)), Point(scaled(x_hi_c), scaled(y_hi_c))), tower, objects, saved);
            if (!clear)
                clear = nearest_clear_wipe_tower_anchor(BoundingBox(Point(scaled(margin), scaled(margin)), Point(scaled(x_hi), scaled(y_hi))),
                                                        tower, objects, saved);
            if (clear) {
                x = static_cast<float>(unscaled(clear->x()));
                y = static_cast<float>(unscaled(clear->y()));
            }
        }
    }
    pos = Vec2f(x, y);
    ArrangePolygon ap;
    ap.poly.contour = Polygon({{scaled(x - brim), scaled(y - brim)}, {scaled(x + w + brim), scaled(y - brim)},
                               {scaled(x + w + brim), scaled(y + depth + brim)}, {scaled(x - brim), scaled(y + depth + brim)}});
    ap.bed_idx        = 0;
    ap.setter         = nullptr;                                    // do not move wipe tower
    ap.translation    = {scaled(0.f), scaled(0.f)};
    ap.name           = "WipeTower";
    ap.is_virt_object = true;
    ap.is_wipe_tower  = true;
    return ap;
}

static void set_tower_position(DynamicPrintConfig &config, float x, float y)
{
    ConfigOptionFloat ox(x), oy(y);
    config.option<ConfigOptionFloats>("wipe_tower_x", true)->set_at(&ox, 0, 0);
    config.option<ConfigOptionFloats>("wipe_tower_y", true)->set_at(&oy, 0, 0);
}

static bool print_by_object(const DynamicPrintConfig &config)
{
    const auto *seq = config.option<ConfigOptionEnum<PrintSequence>>("print_sequence");
    return seq != nullptr && seq->value == PrintSequence::ByObject;
}

void arrange_plate(Model &model, DynamicPrintConfig &config, const std::vector<int> &filament_ids)
{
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
    params.is_seq_print                        = print_by_object(config);
    if (params.is_seq_print)
        params.bed_shrink_x = params.bed_shrink_y = BED_SHRINK_SEQ_PRINT;
    if (auto *ps = config.option<ConfigOptionEnum<PrinterStructure>>("printer_structure"))
        params.align_to_y_axis = ps->value == PrinterStructure::psI3;

    ArrangePolygons selected, unselected;
    for (ModelObject *mo : model.objects)
        for (ModelInstance *mi : mo->instances) {
            if (!mi->printable) continue;
            ArrangePolygon ap = get_instance_arrange_poly(mi, config);
            ap.itemid = int(selected.size());
            selected.emplace_back(std::move(ap));
        }

    // For an STL on a printer with several heads the tower is a fixed item. For a 3MF Orca counts the filaments of
    // objects assigned to the plate, and at this point none is (no plate in the prepared file): no fixed item,
    // fit_wipe_tower() then puts the tower beside the arranged objects.
    if (const int filaments = int(filament_ids.size()); filaments > 0) {
        const bool i3   = params.align_to_y_axis;
        float      brim = config.opt_float("prime_tower_brim_width");
        if (brim < 0.f) brim = 8.f;                                 // auto
        const float margin = WIPE_TOWER_MARGIN + brim;
        set_tower_position(config, std::max(i3 ? I3_WIPE_TOWER_DEFAULT_X_POS : WIPE_TOWER_DEFAULT_X_POS, margin),
                           std::max(i3 ? I3_WIPE_TOWER_DEFAULT_Y_POS : WIPE_TOWER_DEFAULT_Y_POS, margin));
        for (int bed = 0; bed < MAX_PLATE_COUNT; bed++) {
            Vec2f pos;
            Vec3d size;
            ArrangePolygon ap = tower_polygon(model, config, pos, size, filaments, true, false, bed_box(config).size());
            if (bed == 0) set_tower_position(config, pos.x(), pos.y());
            ap.bed_idx = bed;
            unselected.emplace_back(std::move(ap));
        }
    }

    update_arrange_items(selected, unselected, &config, params);
    Points beds = get_shrink_bedpts(&config, params);
    arrange(selected, unselected, beds, params);
    for (ArrangePolygon &ap : selected) {
        if (ap.bed_idx != 0)
            throw Slic3r::RuntimeError(selected.size() > 1 ? "the objects do not fit on the bed" : "the object does not fit on the bed");
        ap.apply();
    }
    // PartPlateList::rebuild_plates_after_arrangement()
    std::sort(model.objects.begin(), model.objects.end(),
              [](auto a, auto b) { return a->instances[0]->arrange_order < b->instances[0]->arrange_order; });
}

void fit_wipe_tower(const Model &model, DynamicPrintConfig &config, bool is_3mf, bool arranged)
{
    if (is_3mf && !arranged) return;                                // no object assigned to the plate, see above
    if (!config.opt_bool("enable_prime_tower")) return;
    int instances = 0;
    for (const ModelObject *mo : model.objects)
        for (int i = 0; i < int(mo->instances.size()); i++) instances += on_plate(*mo, i, config);
    if (print_by_object(config) && instances > 1) return;
    Vec2f pos;
    Vec3d size;
    tower_polygon(model, config, pos, size, 0, false, true, is_3mf ? Vec2d(200., 200.) : bed_box(config).size());
    if (size(0) < EPSILON || size(1) < EPSILON) return;
    set_tower_position(config, pos.x(), pos.y());
}

void check_print_volume(Model &model, const DynamicPrintConfig &config)
{
    std::vector<Pointfs> areas;
    std::vector<double>  heights;
    if (const auto *a = config.option<ConfigOptionPointsGroups>("extruder_printable_area")) areas = a->values;
    if (const auto *h = config.option<ConfigOptionFloatsNullable>("extruder_printable_height")) heights = h->values;
    BuildVolume volume(config.option<ConfigOptionPoints>("printable_area")->values, config.opt_float("printable_height"), areas, heights);
    const unsigned int inside = model.update_print_volume_state(volume);
    for (const ModelObject *mo : model.objects)
        for (const ModelInstance *mi : mo->instances)
            if (mi->printable && mi->print_volume_state == ModelInstancePVS_Partly_Outside)
                throw Slic3r::RuntimeError("an object lies partly outside the print volume");
    if (inside == 0)
        throw Slic3r::RuntimeError("no object is fully inside the print volume");
}

} // namespace minislicer
