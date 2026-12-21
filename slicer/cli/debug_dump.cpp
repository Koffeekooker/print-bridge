// Diagnosis only (minislicer --dump FILE): writes the slicing state after Print::process() as text,
// floats as hex, so that the native and the WebAssembly build can be compared stage by stage.
// Reads Orca's data structures; changes nothing.
#include "libslic3r/Print.hpp"
#include "libslic3r/Layer.hpp"
#include "libslic3r/ExtrusionEntity.hpp"
#include "libslic3r/ExtrusionEntityCollection.hpp"
#include <cstdio>
#include <string>

namespace minislicer {
using namespace Slic3r;

static void dump_entity(FILE *f, const ExtrusionEntity *e, int depth)
{
    if (auto *c = dynamic_cast<const ExtrusionEntityCollection *>(e)) {
        std::fprintf(f, "%*scoll n=%zu nosort=%d\n", depth, "", c->entities.size(), int(c->no_sort));
        for (const ExtrusionEntity *x : c->entities) dump_entity(f, x, depth + 1);
    } else if (auto *l = dynamic_cast<const ExtrusionLoop *>(e)) {
        std::fprintf(f, "%*sloop role=%d n=%zu\n", depth, "", int(l->loop_role()), l->paths.size());
        for (const ExtrusionPath &p : l->paths) dump_entity(f, &p, depth + 1);
    } else if (auto *m = dynamic_cast<const ExtrusionMultiPath *>(e)) {
        std::fprintf(f, "%*smulti n=%zu\n", depth, "", m->paths.size());
        for (const ExtrusionPath &p : m->paths) dump_entity(f, &p, depth + 1);
    } else if (auto *p = dynamic_cast<const ExtrusionPath *>(e)) {
        std::fprintf(f, "%*spath role=%d mm3=%a w=%a h=%a ovh=%a curve=%d smooth=%a n=%zu\n", depth, "", int(p->role()),
                     p->mm3_per_mm, double(p->width), double(p->height), p->overhang_degree, p->curve_degree, p->smooth_speed,
                     p->polyline.points.size());
        std::string s;
        for (const auto &pt : p->polyline.points)
            s += std::to_string(pt.x()) + "," + std::to_string(pt.y()) + "," + std::to_string(pt.z()) + " ";
        std::fprintf(f, "%*s  %s\n", depth, "", s.c_str());
    } else {
        std::fprintf(f, "%*s? %s\n", depth, "", typeid(*e).name());
    }
}

void dump_print(const Print &print, const std::string &file)
{
    FILE *f = std::fopen(file.c_str(), "w");
    if (!f) return;
    for (const PrintObject *obj : print.objects()) {
        for (const Layer *layer : obj->layers()) {
            std::fprintf(f, "LAYER %d z=%a h=%a\n", int(layer->id()), layer->print_z, layer->height);
            for (const ExPolygon &ex : layer->lslices) {
                std::string s;
                for (const Point &pt : ex.contour.points) s += std::to_string(pt.x()) + "," + std::to_string(pt.y()) + " ";
                std::fprintf(f, " lslice holes=%zu %s\n", ex.holes.size(), s.c_str());
            }
            for (const CurledLine &cl : layer->curled_lines)
                std::fprintf(f, " curled %d,%d %d,%d %a\n", int(cl.a.x()), int(cl.a.y()), int(cl.b.x()), int(cl.b.y()), double(cl.curled_height));
            for (size_t r = 0; r < layer->regions().size(); ++r) {
                const LayerRegion *lr = layer->regions()[r];
                std::fprintf(f, " REGION %zu perimeters\n", r);
                dump_entity(f, &lr->perimeters, 2);
                std::fprintf(f, " REGION %zu thin_fills\n", r);
                dump_entity(f, &lr->thin_fills, 2);
                std::fprintf(f, " REGION %zu fills\n", r);
                dump_entity(f, &lr->fills, 2);
            }
        }
        for (const SupportLayer *sl : obj->support_layers()) {
            std::fprintf(f, "SUPPORT %d z=%a h=%a\n", int(sl->id()), sl->print_z, sl->height);
            dump_entity(f, &sl->support_fills, 1);
        }
    }
    std::fclose(f);
}
} // namespace minislicer
