// TestBench's own planted mistakes for gate G6 (test plan section 9; gfxjudge.py own, gfxjudge.md). Never part of EnB-Next.
// The environment variable TB_FAULT names one; "none" plants nothing. It sits between the test scene and the renderer: the
// scene's data and the cell stay right, the renderer is told something wrong. Mistakes in a state reach the cell's own
// draw only (Draw::mesh is set for that one alone).
// To build: in a private checkout of EnB-Next, in tests/gfx/scene_main.cpp, include this file and replace
//     SemanticLog log(*backend);
// in render() by
//     const char *const planted = std::getenv("TB_FAULT");
//     tb::Faulty faulty(*backend, planted != nullptr ? planted : "none");
//     SemanticLog log(faulty);
// and in the function that opens the SDL device leave out `options.validate = true`: the client that ships opens it without,
// and with it SDL's assertion stops the program at target.frame and target.frame_fitted.
#ifndef TB_FAULTS_H
#define TB_FAULTS_H
#include "gfx/backend.h"
#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <map>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>
namespace tb {
using namespace enb::gfx;
using R = RenderState;
using S = StageState;
inline std::uint32_t &r(State &s, R x) { return s.render[static_cast<std::size_t>(x)]; }
inline std::uint32_t &t(State &s, std::uint32_t n, S x) { return s.stage[n][static_cast<std::size_t>(x)]; }
template <class T> std::uint32_t u(T v) { return static_cast<std::uint32_t>(v); }
inline std::uint32_t red_blue(std::uint32_t c) { return (c & 0xFF00FF00u) | (c >> 16 & 255) | (c & 255) << 16; }
inline void red_blue(Color &c) { std::swap(c.r, c.b); }
using Change = void (*)(State &);
template <std::uint32_t N, S X, class T, T A, T B> void exchange(State &s) {
    std::uint32_t &v = t(s, N, X);
    v = v == u(A) ? u(B) : v == u(B) ? u(A) : v;
}
inline bool on(const State &s, std::uint32_t n) { return s.at(0, S::color_op) != u(Op::disable) && s.at(n, S::color_op) != u(Op::disable); }
template <std::uint32_t N> void color_args(State &s) { std::swap(t(s, N, S::color_arg1), t(s, N, S::color_arg2)); }
template <std::uint32_t N> void alpha_args(State &s) { std::swap(t(s, N, S::alpha_arg1), t(s, N, S::alpha_arg2)); }
template <std::uint32_t N> void color_op(State &s) { if (on(s, N)) t(s, N, S::color_op) = u(Op::select_arg1); }
template <std::uint32_t N> void alpha_op(State &s) { if (on(s, N) && t(s, N, S::alpha_op) != u(Op::disable)) t(s, N, S::alpha_op) = u(Op::select_arg1); }
template <std::uint32_t N> void transposed(State &s) { Matrix &m = s.transform[N + 3]; for (int i = 0; i < 4; ++i) for (int k = 0; k < i; ++k) std::swap(m.m[i * 4 + k], m.m[k * 4 + i]); }
template <std::uint32_t N> void no_move(State &s) { Matrix &m = s.transform[N + 3]; for (int i = 8; i < 16; ++i) m.m[i] = i % 5 == 0 ? 1.0f : 0.0f; }
template <std::uint32_t N> void uv_swapped(State &s) { std::swap(t(s, N, S::address_u), t(s, N, S::address_v)); }
template <std::uint32_t N> void isotropic(State &s) { if (t(s, N, S::min_filter) == u(Filter::anisotropic)) t(s, N, S::min_filter) = u(Filter::linear); }
template <std::uint32_t N> void nearest_level(State &s) { if (t(s, N, S::mip_filter) == u(Filter::linear)) t(s, N, S::mip_filter) = u(Filter::point); }
template <class F> void each(State &s, F f) { for (Light &l : s.light) if (l.type != LightType::none) f(l); }

struct Planted {
    const char *name, *field, *what;
    Change change; // null: done elsewhere, by name
};
// clang-format off
inline const std::vector<Planted> &list() {
    static const std::vector<Planted> all{
{"mat.blend.exchanged","mat.blend","source and destination factor exchanged",[](State &s){std::swap(r(s,R::src_blend),r(s,R::dst_blend));}},
{"mat.blend.lost","mat.blend","blending is never switched on",[](State &s){r(s,R::alpha_blend)=0;}},
{"mat.alpha_test.edge","mat.alpha_test","the reference itself falls on the other side: >= as >, <= as <",[](State &s){auto &f=r(s,R::alpha_func);f=f==u(Compare::greater_equal)?u(Compare::greater):f==u(Compare::less_equal)?u(Compare::less):f;}},
{"mat.alpha_test.ref","mat.alpha_test","the reference is always 128",[](State &s){r(s,R::alpha_ref)=128;}},
{"mat.depth.equal","mat.depth","<= as <",[](State &s){if(r(s,R::z_func)==u(Compare::less_equal))r(s,R::z_func)=u(Compare::less);}},
{"mat.depth.reversed","mat.depth","<= as >=",[](State &s){if(r(s,R::z_func)==u(Compare::less_equal))r(s,R::z_func)=u(Compare::greater_equal);}},
{"mat.depth.write_lost","mat.depth","depth is never written",[](State &s){r(s,R::z_write)=0;}},
{"mat.other.zbias_lost","mat.other","the depth offset is ignored",[](State &s){r(s,R::z_bias)=0;}},
{"mat.cull.winding","mat.cull","the other winding is removed",[](State &s){if(r(s,R::cull)==u(Cull::clockwise))r(s,R::cull)=u(Cull::counter_clockwise);}},
{"mat.fog.color","mat.fog","fog colour with red and blue exchanged",[](State &s){r(s,R::fog_color)=red_blue(r(s,R::fog_color));}},
{"mat.fog.start","mat.fog","fog starts at the eye",[](State &s){r(s,R::fog_start)=float_bits(0);}},
{"mat.lighting.ambient","mat.lighting","the scene's ambient light is lost",[](State &s){r(s,R::ambient)=0;}},
{"mat.lighting.color_vertex","mat.lighting","vertex colours are never used for lighting",[](State &s){r(s,R::color_vertex)=0;}},
{"mat.lighting.diffuse_source","mat.lighting","the diffuse colour comes from the second vertex colour",[](State &s){r(s,R::diffuse_source)=u(Source::color1);}},
{"mat.lighting.ambient_source","mat.lighting","the ambient colour comes from the source of the diffuse one",[](State &s){r(s,R::ambient_source)=r(s,R::diffuse_source);}},
{"mat.lighting.emissive_source","mat.lighting","the emissive colour comes from the vertex",[](State &s){r(s,R::emissive_source)=u(Source::color0);}},
{"mat.lighting.specular_source","mat.lighting","the specular colour comes from the vertex",[](State &s){r(s,R::specular_source)=u(Source::color0);}},
{"mat.color_write.reversed","mat.color_write","the mask's red and blue exchanged",[](State &s){auto &m=r(s,R::color_write);m=(m&10)|(m&1)<<2|(m&4)>>2;}},
{"mat.color_write.lost","mat.color_write","the mask is ignored, every channel is written",[](State &s){r(s,R::color_write)=15;}},
{"mat.other.fill","mat.other","wireframe is drawn solid",[](State &s){r(s,R::fill)=u(Fill::solid);}},
{"mat.other.texture_factor","mat.other","texture factor with red and blue exchanged",[](State &s){r(s,R::texture_factor)=red_blue(r(s,R::texture_factor));}},
{"mat.other.specular","mat.other","the highlight is added always",[](State &s){r(s,R::specular_enable)=1;}},
{"mat.stage0.color_op","mat.stages","stage 0 colour: the first argument alone",color_op<0>},
{"mat.stage1.color_op","mat.stages","stage 1 colour: the first argument alone",color_op<1>},
{"mat.stage0.color_args","mat.stages","stage 0 colour: arguments exchanged",color_args<0>},
{"mat.stage1.color_args","mat.stages","stage 1 colour: arguments exchanged",color_args<1>},
{"mat.stage0.alpha_op","mat.stages","stage 0 alpha: the first argument alone",alpha_op<0>},
{"mat.stage1.alpha_op","mat.stages","stage 1 alpha: the first argument alone",alpha_op<1>},
{"mat.stage0.alpha_args","mat.stages","stage 0 alpha: arguments exchanged",alpha_args<0>},
{"mat.stage1.alpha_args","mat.stages","stage 1 alpha: arguments exchanged",alpha_args<1>},
{"mat.stage0.coordinates","mat.stages","stage 0 made coordinates: normal and position exchanged",exchange<0,S::coord_source,CoordSource,CoordSource::camera_normal,CoordSource::camera_position>},
{"mat.stage1.coordinates","mat.stages","stage 1 reads the first uv set always",[](State &s){t(s,1,S::coord_index)=0;}},
{"mat.stage0.projected","mat.stages","no division by the last coordinate",[](State &s){t(s,0,S::projected)=0;}},
{"mat.stage0.address","mat.stages","stage 0 address modes of u and v exchanged",uv_swapped<0>},
{"mat.stage0.wrap","mat.stages","stage 0 wrap and clamp exchanged",[](State &s){exchange<0,S::address_u,Address,Address::wrap,Address::clamp>(s);exchange<0,S::address_v,Address,Address::wrap,Address::clamp>(s);}},
{"mat.stage1.wrap","mat.stages","stage 1 wrap and clamp exchanged",[](State &s){exchange<1,S::address_u,Address,Address::wrap,Address::clamp>(s);exchange<1,S::address_v,Address,Address::wrap,Address::clamp>(s);}},
{"mat.stage0.min_filter","mat.stages","stage 0 anisotropic filtering lost, linear instead",isotropic<0>},
{"mat.stage1.min_filter","mat.stages","stage 1 anisotropic filtering lost, linear instead",isotropic<1>},
{"mat.stage1.min_point","mat.stages","stage 1 is reduced by single points",[](State &s){if(t(s,1,S::min_filter)==u(Filter::linear))t(s,1,S::min_filter)=u(Filter::point);}},
{"mat.stage0.mag_filter","mat.stages","stage 0 enlarged in blocks",[](State &s){if(t(s,0,S::min_filter)!=u(Filter::anisotropic))t(s,0,S::mag_filter)=u(Filter::point);}},
{"mat.stage0.mip_filter","mat.stages","stage 0 takes the nearest level, no blend between levels",nearest_level<0>},
{"mat.stage1.mip_filter","mat.stages","stage 1 takes the nearest level, no blend between levels",nearest_level<1>},
{"texm.stage0.transposed","texm","stage 0 matrix with rows and columns exchanged",transposed<0>},
{"texm.stage1.transposed","texm","stage 1 matrix with rows and columns exchanged",transposed<1>},
{"texm.stage0.no_move","texm","stage 0 matrix without its lower two rows (movement)",no_move<0>},
{"texm.stage1.no_move","texm","stage 1 matrix without its lower two rows (movement)",no_move<1>},
{"texm.exchanged","texm","the two stages' matrices exchanged",[](State &s){std::swap(s.transform[3],s.transform[4]);}},
{"lights.type","lights","a point light is taken as directional",[](State &s){each(s,[](Light &l){if(l.type==LightType::point)l.type=LightType::directional;});}},
{"lights.diffuse","lights","diffuse colour with red and blue exchanged",[](State &s){each(s,[](Light &l){red_blue(l.diffuse);});}},
{"lights.ambient","lights","the light's own ambient colour lost",[](State &s){each(s,[](Light &l){l.ambient=Color{};});}},
{"lights.specular","lights","the light's specular colour is its diffuse one",[](State &s){each(s,[](Light &l){l.specular=l.diffuse;});}},
{"lights.position","lights","position with z negated",[](State &s){each(s,[](Light &l){l.position.z=-l.position.z;});}},
{"lights.direction","lights","direction reversed",[](State &s){each(s,[](Light &l){l.direction={-l.direction.x,-l.direction.y,-l.direction.z};});}},
{"lights.range","lights","range ten times too short",[](State &s){each(s,[](Light &l){l.range/=10;});}},
{"lights.attenuation","lights","the linear part of the attenuation lost",[](State &s){each(s,[](Light &l){l.attenuation[1]=0;});}},
{"lights.first_lost","lights","the first light is missing",[](State &s){s.light[0]=Light{};}},
{"material.diffuse","material","diffuse colour with red and blue exchanged",[](State &s){red_blue(s.material.diffuse);}},
{"material.diffuse_alpha","material","opacity always 1",[](State &s){s.material.diffuse.a=1;}},
{"material.ambient","material","the diffuse colour is used as ambient",[](State &s){s.material.ambient=s.material.diffuse;}},
{"material.specular","material","specular colour lost",[](State &s){s.material.specular=Color{};}},
{"material.emissive","material","emissive colour lost",[](State &s){s.material.emissive=Color{};}},
{"material.power","material","the highlight's sharpness is always 1",[](State &s){s.material.power=1;}},
{"bump.matrix_sign","bump","the matrix's second row negated",[](State &s){for(Bump &b:s.bump){b.m10=-b.m10;b.m11=-b.m11;}}},
{"bump.matrix_lost","bump","no displacement",[](State &s){for(Bump &b:s.bump)b.m00=b.m01=b.m10=b.m11=0;}},
{"bump.scale","bump","luminance scale twice as large",[](State &s){for(Bump &b:s.bump)b.luminance_scale*=2;}},
{"bump.offset","bump","luminance offset negated",[](State &s){for(Bump &b:s.bump)b.luminance_offset=-b.luminance_offset;}},
{"viewport.y","viewport","one pixel too low",[](State &s){++s.viewport.y;s.viewport.height-=1;}},
{"viewport.size","viewport","one pixel too narrow",[](State &s){s.viewport.width-=1;}},
{"viewport.min_z","viewport","the near end of the depth range is 0",[](State &s){s.viewport.min_z=0;}},
{"viewport.max_z","viewport","the far end of the depth range is 1",[](State &s){s.viewport.max_z=1;}},
{"target.frame","target","what belongs in a texture is drawn into the frame",nullptr},
{"target.frame_fitted","target","as target.frame, the viewport cut to the frame so that it can be drawn",nullptr},
{"target.lost","target","what was drawn into a texture is gone when it is read",nullptr},
{"tex.bgra8","A8R8G8B8","red and blue exchanged",nullptr},
{"tex.bgrx8","X8R8G8B8","red and blue exchanged",nullptr},
{"tex.bgr565","R5G6B5","red and blue exchanged",nullptr},
{"tex.bgra5551","A1R5G5B5","red and blue exchanged",nullptr},
{"tex.bgrx5551","X1R5G5B5","red and blue exchanged",nullptr},
{"tex.bgra4444","A4R4G4B4","red and blue exchanged",nullptr},
{"tex.l8","L8","half as bright",nullptr},
{"tex.a8","A8","half as opaque",nullptr},
{"tex.u8v8","V8U8","u and v exchanged",nullptr},
{"tex.bc1","DXT1","the block's two colours exchanged",nullptr},
{"tex.bc2","DXT2","the four rows of a block's alpha upside down",nullptr},
{"tex.bc3","DXT5","the block's two alpha values exchanged",nullptr},
{"tex.mips","mips","all smaller levels stay empty",nullptr},
{"tex.yuv","movie","the two colour planes exchanged",nullptr},
    };
    return all;
}
// clang-format on

class Faulty : public Backend {
public:
    Faulty(Backend &inner, const std::string &name) : inner_(inner) {
        for (const Planted &p : list())
            if (name == p.name) fault_ = &p;
        if (fault_ == nullptr && name != "none") throw std::runtime_error("no such mistake: " + name);
    }
    bool is(const char *name) const { return fault_ != nullptr && std::strcmp(fault_->name, name) == 0; }
    const char *name() const override { return inner_.name(); }
    bool resize(std::uint32_t w, std::uint32_t h) override { return inner_.resize(w, h); }
    bool create_texture(Handle h, const TextureDesc &d) override { targets_[h] = d.target; return inner_.create_texture(h, d); }
    void update_texture(const TextureUpdate &in) override {
        const FormatInfo f = format_info(in.format);
        const std::size_t rows = (in.region.height + f.block_size - 1) / f.block_size;
        const std::size_t across = (in.region.width + f.block_size - 1) / f.block_size, bytes = across * f.block_bytes;
        std::vector<std::uint8_t> copy(rows * bytes);
        for (std::size_t y = 0; y < rows; ++y)
            std::memcpy(&copy[y * bytes], static_cast<const std::uint8_t *>(in.data) + y * in.pitch, bytes);
        if (!altered(in.format, in.region.level, copy)) return inner_.update_texture(in);
        TextureUpdate out = in;
        out.data = copy.data();
        out.pitch = bytes;
        inner_.update_texture(out);
    }
    bool update_texture_yuv(Handle h, const YuvImage &in) override {
        YuvImage out = in;
        if (is("tex.yuv")) { std::swap(out.plane[1], out.plane[2]); std::swap(out.pitch[1], out.pitch[2]); }
        return inner_.update_texture_yuv(h, out);
    }
    bool copy_texture(const TextureCopy &c) override { return inner_.copy_texture(c); }
    void destroy_texture(Handle h) override { inner_.destroy_texture(h); }
    bool create_buffer(Handle h, const BufferDesc &d) override { return inner_.create_buffer(h, d); }
    void update_buffer(const BufferUpdate &b) override { inner_.update_buffer(b); }
    void destroy_buffer(Handle h) override { inner_.destroy_buffer(h); }
    void clear(const Clear &c) override { inner_.clear(c); }
    void draw(const State &state, const Draw &draw) override {
        State s = state;
        Draw d = draw;
        if (is("target.frame") && s.target != frame_target) { s.target = frame_target; d.target_has_depth = true; }
        if (is("target.frame_fitted") && s.target != frame_target) {
            s.target = frame_target; d.target_has_depth = true;
            s.viewport.width = std::min(s.viewport.width, decltype(s.viewport.width){64});
            s.viewport.height = std::min(s.viewport.height, decltype(s.viewport.height){64});
        }
        if (d.mesh != nullptr) {
            if (is("target.lost"))
                for (Handle h : s.texture)
                    if (h != no_handle && targets_[h]) {
                        Clear c{};
                        c.target = h; c.whole = true; c.color = true;
                        c.viewport.width = c.viewport.height = 1; // not read when `whole`
                        inner_.clear(c);
                    }
            if (fault_ != nullptr && fault_->change != nullptr) fault_->change(s);
        }
        inner_.draw(s, d);
    }
    bool draw_sky(const SkyScene &a, const SkyView &b) override { return inner_.draw_sky(a, b); }
    bool draw_sky_bloom() override { return inner_.draw_sky_bloom(); }
    bool prepare_sky(const SkyScene &a, const SkyView &b) override { return inner_.prepare_sky(a, b); }
    bool sky_ready() const override { return inner_.sky_ready(); }
    bool sky_field_refused() const override { return inner_.sky_field_refused(); }
    void flush() override { inner_.flush(); }
    bool read_texture(Handle h, const Region &f, void *d, std::size_t p) override { return inner_.read_texture(h, f, d, p); }

private:
    // Red and blue of 16-bit texels: `low` bits each, blue lowest, red above `up` bits.
    static void words(std::vector<std::uint8_t> &b, std::uint32_t mask, int up) {
        for (std::size_t i = 0; i + 1 < b.size(); i += 2) {
            const std::uint32_t v = b[i] | b[i + 1] << 8;
            const std::uint32_t o = (v & ~(mask | mask << up)) | (v & mask) << up | (v >> up & mask);
            b[i] = static_cast<std::uint8_t>(o); b[i + 1] = static_cast<std::uint8_t>(o >> 8);
        }
    }
    bool altered(Format f, std::uint32_t level, std::vector<std::uint8_t> &b) const {
        if (is("tex.mips") && level > 0) { std::fill(b.begin(), b.end(), std::uint8_t{0}); return true; }
        if ((is("tex.bgra8") && f == Format::bgra8) || (is("tex.bgrx8") && f == Format::bgrx8)) {
            for (std::size_t i = 0; i < b.size(); i += 4) std::swap(b[i], b[i + 2]);
        } else if (is("tex.bgr565") && f == Format::bgr565) words(b, 31, 11);
        else if ((is("tex.bgra5551") && f == Format::bgra5551) || (is("tex.bgrx5551") && f == Format::bgrx5551)) words(b, 31, 10);
        else if (is("tex.bgra4444") && f == Format::bgra4444) words(b, 15, 8);
        else if ((is("tex.l8") && f == Format::l8) || (is("tex.a8") && f == Format::a8)) { for (std::uint8_t &v : b) v = v >> 1; }
        else if (is("tex.u8v8") && f == Format::u8v8) { for (std::size_t i = 0; i < b.size(); i += 2) std::swap(b[i], b[i + 1]); }
        else if (is("tex.bc1") && f == Format::bc1) { for (std::size_t i = 0; i < b.size(); i += 8) { std::swap(b[i], b[i + 2]); std::swap(b[i + 1], b[i + 3]); } }
        else if (is("tex.bc2") && f == Format::bc2) { for (std::size_t i = 0; i < b.size(); i += 16) for (int k = 0; k < 2; ++k) { std::swap(b[i + k], b[i + 6 + k]); std::swap(b[i + 2 + k], b[i + 4 + k]); } }
        else if (is("tex.bc3") && f == Format::bc3) { for (std::size_t i = 0; i < b.size(); i += 16) std::swap(b[i], b[i + 1]); }
        else return false;
        return true;
    }
    Backend &inner_;
    const Planted *fault_ = nullptr;
    std::map<Handle, bool> targets_;
};
} // namespace tb
#endif
