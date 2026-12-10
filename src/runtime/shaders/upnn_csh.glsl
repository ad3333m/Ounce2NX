#version 460
// The game's neural upscaler dispatch as a bilinear resize (src/runtime/nvn_dk.c
// nn_up): from the texture the network samples to the image it writes, both
// bound from the game's own handles, as the network declares them (texture 0,
// image 0 as rgba8: the image's own format is what the store writes). Four
// texel fetches: the format is decoded by the texture unit (the game's
// input is E5BGR9, which the 2D engine copies as raw bits: EVT120's false
// colours), and the game's sampler plays no part.
layout(local_size_x = 8, local_size_y = 8) in;
layout(binding = 0) uniform sampler2D src;
layout(binding = 0, rgba8) uniform writeonly image2D dst;
// x, y: the image's width and height.
layout(binding = 0, std140) uniform Par { uvec4 dst_size; };

void main()
{
    ivec2 p = ivec2(gl_GlobalInvocationID.xy);
    ivec2 ds = ivec2(dst_size.xy);
    if (p.x >= ds.x || p.y >= ds.y) {
        return;
    }
    ivec2 ss = max(textureSize(src, 0), ivec2(1));
    vec2 f = (vec2(p) + 0.5) * vec2(ss) / vec2(ds) - 0.5;
    vec2 fl = floor(f);
    vec2 t = f - fl;
    ivec2 a = clamp(ivec2(fl), ivec2(0), ss - 1);
    ivec2 b = clamp(ivec2(fl) + 1, ivec2(0), ss - 1);
    vec3 c00 = texelFetch(src, a, 0).rgb;
    vec3 c10 = texelFetch(src, ivec2(b.x, a.y), 0).rgb;
    vec3 c01 = texelFetch(src, ivec2(a.x, b.y), 0).rgb;
    vec3 c11 = texelFetch(src, b, 0).rgb;
    imageStore(dst, p, vec4(mix(mix(c00, c10, t.x), mix(c01, c11, t.x), t.y), 1.0));
}
