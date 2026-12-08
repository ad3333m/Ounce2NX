// Test replacement for a5b1bd74e47458d7 (the game's full-screen quad): the
// position straight from the vertex, no constant buffer. Isolates a GPU trap.
#version 450 core
#extension GL_ARB_gpu_shader_int64 : enable
#extension GL_ARB_shader_ballot : enable
#extension GL_ARB_shader_group_vote : enable
#extension GL_EXT_shader_image_load_formatted : enable
#extension GL_EXT_texture_shadow_lod : enable
#extension GL_ARB_shader_draw_parameters : enable
#extension GL_ARB_shader_viewport_layer_array : enable
#extension GL_NV_viewport_array2 : enable
#pragma optionNV(fastmath off)

const int undef = 0;

layout (binding = 0, std140) uniform _support_buffer
{
    uint alpha_test;
    uint is_bgra[8];
    precise vec4 viewport_inverse;
    precise vec4 viewport_size;
    int frag_scale_count;
    precise float render_scale[73];
    ivec4 tfe_offset;
    int tfe_vertex_count;
} support_buffer;

layout (binding = 1, std140) uniform _vp_c3
{
    precise vec4 data[4096];
} vp_c3;

layout (location = 0) in vec4 in_attr0;

layout (location = 0) out vec4 out_attr0;


void main()
{
    gl_Position = vec4(in_attr0.x * 2.0, in_attr0.y * 2.0, 0.0, 1.0);
    out_attr0 = vec4(in_attr0.x + 0.5, 0.5 - in_attr0.y, 0.0, 1.0);
}
