#version 460
// banjo-dk ubo=0x5 ssbo=0x4000 tex=0 vin=0,3

out float gl_ClipDistance[1];

uint _90;

layout(binding = 0, std140) uniform type_ConstantBuffer_RenutUboFloat
{
    vec4 v[256];
} g_UboVertex;

layout(binding = 2, std140) uniform type_ConstantBuffer_RenutUboShared
{
    uvec4 v[97];
} g_UboShared;

layout(binding = 14, std430) buffer type_RWByteAddressBuffer
{
    uint _m0[];
} g_DkMemExport;

layout(location = 0) in vec4 in_var_POSITION0;
layout(location = 1) in vec4 in_var_NORMAL0;

void main()
{
    float _133;
    float _135;
    bool _138;
    vec4 _115 = (in_var_POSITION0 * 0.5) + g_UboVertex.v[9u].xyzw;
    vec4 _117 = in_var_NORMAL0.xxxx * vec4(0.0, 1.0, 0.0, 0.0);
    vec4 _121 = _117 + g_UboVertex.v[12u].xyzw;
    do
    {
        _133 = _121.y - 8388608.0;
        _135 = _121.w - 8388608.0;
        _138 = !(!(_133 >= 0.0));
        bool _143;
        if (_138)
        {
            _143 = !(_135 >= 0.0);
        }
        else
        {
            _143 = true;
        }
        if (_143)
        {
            break;
        }
        uint _146 = uint(_133);
        if (_146 >= uint(_135))
        {
            break;
        }
        uint _152 = floatBitsToUint(_121.z);
        vec4 _107 = _115;
        uint _154 = (_152 >> 8u) & 63u;
        uint _156 = (_152 >> 16u) & 7u;
        uvec4 _106;
        uint _305;
        do
        {
            _106 = uvec4(0u);
            uint _203;
            bool _204;
            switch (_154)
            {
                case 36u:
                {
                    _106.x = floatBitsToUint(_107.x);
                    _203 = 1u;
                    _204 = true;
                    break;
                }
                case 37u:
                {
                    uvec2 _170 = floatBitsToUint(_115.xy);
                    _106 = uvec4(_170.x, _170.y, _106.z, _106.w);
                    _203 = 2u;
                    _204 = true;
                    break;
                }
                case 38u:
                {
                    _106 = floatBitsToUint(_115);
                    _203 = 4u;
                    _204 = true;
                    break;
                }
                case 31u:
                {
                    _106.x = packHalf2x16(vec2(_107.x, 0.0)) | (packHalf2x16(vec2(_107.y, 0.0)) << 16u);
                    _203 = 1u;
                    _204 = true;
                    break;
                }
                case 32u:
                {
                    uvec2 _200 = uvec2(packHalf2x16(vec2(_115.x, 0.0)), packHalf2x16(vec2(_115.z, 0.0))) | (uvec2(packHalf2x16(vec2(_115.y, 0.0)), packHalf2x16(vec2(_115.w, 0.0))) << uvec2(16u));
                    _106 = uvec4(_200.x, _200.y, _106.z, _106.w);
                    _203 = 2u;
                    _204 = true;
                    break;
                }
                default:
                {
                    _203 = _90;
                    _204 = false;
                    break;
                }
            }
            if (_204)
            {
                _305 = _203;
                break;
            }
            uvec4 _105;
            uint _215;
            uint _216;
            bool _217;
            switch (_154)
            {
                case 6u:
                {
                    _105 = uvec4(8u);
                    _215 = _203;
                    _216 = 1u;
                    _217 = _204;
                    break;
                }
                case 7u:
                {
                    _105 = uvec4(10u, 10u, 10u, 2u);
                    _215 = _203;
                    _216 = 1u;
                    _217 = _204;
                    break;
                }
                case 25u:
                {
                    _105 = uvec4(16u, 16u, 0u, 0u);
                    _215 = _203;
                    _216 = 1u;
                    _217 = _204;
                    break;
                }
                case 26u:
                {
                    _105 = uvec4(16u);
                    _215 = _203;
                    _216 = 2u;
                    _217 = _204;
                    break;
                }
                case 33u:
                {
                    _105 = uvec4(32u, 0u, 0u, 0u);
                    _215 = _203;
                    _216 = 1u;
                    _217 = _204;
                    break;
                }
                case 34u:
                {
                    _105 = uvec4(32u, 32u, 0u, 0u);
                    _215 = _203;
                    _216 = 2u;
                    _217 = _204;
                    break;
                }
                case 35u:
                {
                    _105 = uvec4(32u);
                    _215 = _203;
                    _216 = 4u;
                    _217 = _204;
                    break;
                }
                default:
                {
                    _215 = 0u;
                    _216 = _90;
                    _217 = true;
                    break;
                }
            }
            if (_217)
            {
                _305 = _215;
                break;
            }
            bool _220 = (_156 & 1u) != 0u;
            bool _222 = (_156 & 2u) != 0u;
            uint _225;
            for (uint _224 = 0u, _227 = 0u; _227 < 4u; _224 = _225, _227++)
            {
                if (_105[_227] == 0u)
                {
                    break;
                }
                uint _297;
                if (_105[_227] == 32u)
                {
                    uint _265;
                    if (_222)
                    {
                        uint _253;
                        if (_220)
                        {
                            _253 = uint(int(_107[_227]));
                        }
                        else
                        {
                            _253 = uint(max(_107[_227], 0.0));
                        }
                        _265 = _253;
                    }
                    else
                    {
                        uint _264;
                        if (_220)
                        {
                            _264 = uint(int(clamp(_107[_227], -1.0, 1.0) * 2147483648.0));
                        }
                        else
                        {
                            _264 = uint(clamp(_107[_227], 0.0, 1.0) * 4294967296.0);
                        }
                        _265 = _264;
                    }
                    _297 = _265;
                }
                else
                {
                    float _278;
                    if (_220)
                    {
                        _278 = float((1u << ((_105[_227] - 1u) & 31u)) - 1u);
                    }
                    else
                    {
                        _278 = float((1u << (_105[_227] & 31u)) - 1u);
                    }
                    float _290;
                    if (_222)
                    {
                        _290 = _107[_227];
                    }
                    else
                    {
                        float _287;
                        if (_220)
                        {
                            _287 = clamp(_107[_227], -1.0, 1.0);
                        }
                        else
                        {
                            _287 = clamp(_107[_227], 0.0, 1.0);
                        }
                        _290 = roundEven(_287 * _278);
                    }
                    _297 = uint(int(_290)) & ((1u << (_105[_227] & 31u)) - 1u);
                }
                uint _298 = _224 >> 5u;
                _106[_298] |= (_297 << ((_224 & 31u) & 31u));
                _225 = _224 + _105[_227];
            }
            _305 = _216;
            break;
        } while(false);
        bool _312;
        if (!(_305 == 0u))
        {
            _312 = (_152 & 7u) > 3u;
        }
        else
        {
            _312 = true;
        }
        if (_312)
        {
            break;
        }
        uint _315 = _305 * 4u;
        uint _321 = ((floatBitsToUint(_121.x) & 1073741823u) * 4u) + (_146 * _315);
        uvec4 _108[4] = uvec4[](g_UboShared.v[61u], g_UboShared.v[62u], g_UboShared.v[63u], g_UboShared.v[64u]);
        bool _389;
        uint _324 = 0u;
        for (;;)
        {
            if (_324 < 4u)
            {
                bool _341;
                if (!(_321 < _108[_324].x))
                {
                    _341 = (_321 + _315) > (_108[_324].x + _108[_324].y);
                }
                else
                {
                    _341 = true;
                }
                if (_341)
                {
                    _324++;
                    continue;
                }
                uint _345 = _108[_324].z + (_321 - _108[_324].x);
                for (uint _347 = 0u; _347 < _305; _347++)
                {
                    uint _357 = _152 & 7u;
                    uint _386;
                    do
                    {
                        if (_357 == 2u)
                        {
                            _386 = (((_106[_347] >> 24u) | ((_106[_347] >> 8u) & 65280u)) | ((_106[_347] << 8u) & 16711680u)) | (_106[_347] << 24u);
                            break;
                        }
                        if (_357 == 1u)
                        {
                            _386 = ((_106[_347] >> 8u) & 16711935u) | ((_106[_347] << 8u) & 4278255360u);
                            break;
                        }
                        if (_357 == 3u)
                        {
                            _386 = (_106[_347] >> 16u) | (_106[_347] << 16u);
                            break;
                        }
                        _386 = _106[_347];
                        break;
                    } while(false);
                    g_DkMemExport._m0[(_345 + (_347 * 4u)) >> 2u] = _386;
                }
                _389 = true;
                break;
            }
            else
            {
                _389 = false;
                break;
            }
        }
        if (_389)
        {
            break;
        }
        break;
    } while(false);
    vec4 _391 = _115.wzyx;
    do
    {
        bool _398;
        if (_138)
        {
            _398 = !(_135 >= 0.0);
        }
        else
        {
            _398 = true;
        }
        if (_398)
        {
            break;
        }
        uint _402 = uint(_133) + 1u;
        if (_402 >= uint(_135))
        {
            break;
        }
        uint _408 = floatBitsToUint(_121.z);
        vec4 _103 = _391;
        uint _410 = (_408 >> 8u) & 63u;
        uint _412 = (_408 >> 16u) & 7u;
        uvec4 _102;
        uint _561;
        do
        {
            _102 = uvec4(0u);
            uint _459;
            bool _460;
            switch (_410)
            {
                case 36u:
                {
                    _102.x = floatBitsToUint(_103.x);
                    _459 = 1u;
                    _460 = true;
                    break;
                }
                case 37u:
                {
                    uvec2 _426 = floatBitsToUint(_115.wz);
                    _102 = uvec4(_426.x, _426.y, _102.z, _102.w);
                    _459 = 2u;
                    _460 = true;
                    break;
                }
                case 38u:
                {
                    _102 = floatBitsToUint(_391);
                    _459 = 4u;
                    _460 = true;
                    break;
                }
                case 31u:
                {
                    _102.x = packHalf2x16(vec2(_103.x, 0.0)) | (packHalf2x16(vec2(_103.y, 0.0)) << 16u);
                    _459 = 1u;
                    _460 = true;
                    break;
                }
                case 32u:
                {
                    uvec2 _456 = uvec2(packHalf2x16(vec2(_115.w, 0.0)), packHalf2x16(vec2(_115.y, 0.0))) | (uvec2(packHalf2x16(vec2(_115.z, 0.0)), packHalf2x16(vec2(_115.x, 0.0))) << uvec2(16u));
                    _102 = uvec4(_456.x, _456.y, _102.z, _102.w);
                    _459 = 2u;
                    _460 = true;
                    break;
                }
                default:
                {
                    _459 = _90;
                    _460 = false;
                    break;
                }
            }
            if (_460)
            {
                _561 = _459;
                break;
            }
            uvec4 _101;
            uint _471;
            uint _472;
            bool _473;
            switch (_410)
            {
                case 6u:
                {
                    _101 = uvec4(8u);
                    _471 = _459;
                    _472 = 1u;
                    _473 = _460;
                    break;
                }
                case 7u:
                {
                    _101 = uvec4(10u, 10u, 10u, 2u);
                    _471 = _459;
                    _472 = 1u;
                    _473 = _460;
                    break;
                }
                case 25u:
                {
                    _101 = uvec4(16u, 16u, 0u, 0u);
                    _471 = _459;
                    _472 = 1u;
                    _473 = _460;
                    break;
                }
                case 26u:
                {
                    _101 = uvec4(16u);
                    _471 = _459;
                    _472 = 2u;
                    _473 = _460;
                    break;
                }
                case 33u:
                {
                    _101 = uvec4(32u, 0u, 0u, 0u);
                    _471 = _459;
                    _472 = 1u;
                    _473 = _460;
                    break;
                }
                case 34u:
                {
                    _101 = uvec4(32u, 32u, 0u, 0u);
                    _471 = _459;
                    _472 = 2u;
                    _473 = _460;
                    break;
                }
                case 35u:
                {
                    _101 = uvec4(32u);
                    _471 = _459;
                    _472 = 4u;
                    _473 = _460;
                    break;
                }
                default:
                {
                    _471 = 0u;
                    _472 = _90;
                    _473 = true;
                    break;
                }
            }
            if (_473)
            {
                _561 = _471;
                break;
            }
            bool _476 = (_412 & 1u) != 0u;
            bool _478 = (_412 & 2u) != 0u;
            uint _481;
            for (uint _480 = 0u, _483 = 0u; _483 < 4u; _480 = _481, _483++)
            {
                if (_101[_483] == 0u)
                {
                    break;
                }
                uint _553;
                if (_101[_483] == 32u)
                {
                    uint _521;
                    if (_478)
                    {
                        uint _509;
                        if (_476)
                        {
                            _509 = uint(int(_103[_483]));
                        }
                        else
                        {
                            _509 = uint(max(_103[_483], 0.0));
                        }
                        _521 = _509;
                    }
                    else
                    {
                        uint _520;
                        if (_476)
                        {
                            _520 = uint(int(clamp(_103[_483], -1.0, 1.0) * 2147483648.0));
                        }
                        else
                        {
                            _520 = uint(clamp(_103[_483], 0.0, 1.0) * 4294967296.0);
                        }
                        _521 = _520;
                    }
                    _553 = _521;
                }
                else
                {
                    float _534;
                    if (_476)
                    {
                        _534 = float((1u << ((_101[_483] - 1u) & 31u)) - 1u);
                    }
                    else
                    {
                        _534 = float((1u << (_101[_483] & 31u)) - 1u);
                    }
                    float _546;
                    if (_478)
                    {
                        _546 = _103[_483];
                    }
                    else
                    {
                        float _543;
                        if (_476)
                        {
                            _543 = clamp(_103[_483], -1.0, 1.0);
                        }
                        else
                        {
                            _543 = clamp(_103[_483], 0.0, 1.0);
                        }
                        _546 = roundEven(_543 * _534);
                    }
                    _553 = uint(int(_546)) & ((1u << (_101[_483] & 31u)) - 1u);
                }
                uint _554 = _480 >> 5u;
                _102[_554] |= (_553 << ((_480 & 31u) & 31u));
                _481 = _480 + _101[_483];
            }
            _561 = _472;
            break;
        } while(false);
        bool _568;
        if (!(_561 == 0u))
        {
            _568 = (_408 & 7u) > 3u;
        }
        else
        {
            _568 = true;
        }
        if (_568)
        {
            break;
        }
        uint _571 = _561 * 4u;
        uint _577 = ((floatBitsToUint(_121.x) & 1073741823u) * 4u) + (_402 * _571);
        uvec4 _104[4] = uvec4[](g_UboShared.v[61u], g_UboShared.v[62u], g_UboShared.v[63u], g_UboShared.v[64u]);
        bool _645;
        uint _580 = 0u;
        for (;;)
        {
            if (_580 < 4u)
            {
                bool _597;
                if (!(_577 < _104[_580].x))
                {
                    _597 = (_577 + _571) > (_104[_580].x + _104[_580].y);
                }
                else
                {
                    _597 = true;
                }
                if (_597)
                {
                    _580++;
                    continue;
                }
                uint _601 = _104[_580].z + (_577 - _104[_580].x);
                for (uint _603 = 0u; _603 < _561; _603++)
                {
                    uint _613 = _408 & 7u;
                    uint _642;
                    do
                    {
                        if (_613 == 2u)
                        {
                            _642 = (((_102[_603] >> 24u) | ((_102[_603] >> 8u) & 65280u)) | ((_102[_603] << 8u) & 16711680u)) | (_102[_603] << 24u);
                            break;
                        }
                        if (_613 == 1u)
                        {
                            _642 = ((_102[_603] >> 8u) & 16711935u) | ((_102[_603] << 8u) & 4278255360u);
                            break;
                        }
                        if (_613 == 3u)
                        {
                            _642 = (_102[_603] >> 16u) | (_102[_603] << 16u);
                            break;
                        }
                        _642 = _102[_603];
                        break;
                    } while(false);
                    g_DkMemExport._m0[(_601 + (_603 * 4u)) >> 2u] = _642;
                }
                _645 = true;
                break;
            }
            else
            {
                _645 = false;
                break;
            }
        }
        if (_645)
        {
            break;
        }
        break;
    } while(false);
    if (_115.x > 0.0)
    {
        vec4 _654 = _117 + g_UboVertex.v[36u].xyzw;
        vec4 _655 = _115 * 2.0;
        do
        {
            float _659 = _654.y - 8388608.0;
            float _661 = _654.w - 8388608.0;
            bool _669;
            if (!(!(_659 >= 0.0)))
            {
                _669 = !(_661 >= 0.0);
            }
            else
            {
                _669 = true;
            }
            if (_669)
            {
                break;
            }
            uint _672 = uint(_659);
            if (_672 >= uint(_661))
            {
                break;
            }
            uint _678 = floatBitsToUint(_654.z);
            vec4 _99 = _655;
            uint _680 = (_678 >> 8u) & 63u;
            uint _682 = (_678 >> 16u) & 7u;
            uvec4 _98;
            uint _831;
            do
            {
                _98 = uvec4(0u);
                uint _729;
                bool _730;
                switch (_680)
                {
                    case 36u:
                    {
                        _98.x = floatBitsToUint(_99.x);
                        _729 = 1u;
                        _730 = true;
                        break;
                    }
                    case 37u:
                    {
                        uvec2 _696 = floatBitsToUint(_655.xy);
                        _98 = uvec4(_696.x, _696.y, _98.z, _98.w);
                        _729 = 2u;
                        _730 = true;
                        break;
                    }
                    case 38u:
                    {
                        _98 = floatBitsToUint(_655);
                        _729 = 4u;
                        _730 = true;
                        break;
                    }
                    case 31u:
                    {
                        _98.x = packHalf2x16(vec2(_99.x, 0.0)) | (packHalf2x16(vec2(_99.y, 0.0)) << 16u);
                        _729 = 1u;
                        _730 = true;
                        break;
                    }
                    case 32u:
                    {
                        uvec2 _726 = uvec2(packHalf2x16(vec2(_655.x, 0.0)), packHalf2x16(vec2(_655.z, 0.0))) | (uvec2(packHalf2x16(vec2(_655.y, 0.0)), packHalf2x16(vec2(_655.w, 0.0))) << uvec2(16u));
                        _98 = uvec4(_726.x, _726.y, _98.z, _98.w);
                        _729 = 2u;
                        _730 = true;
                        break;
                    }
                    default:
                    {
                        _729 = _90;
                        _730 = false;
                        break;
                    }
                }
                if (_730)
                {
                    _831 = _729;
                    break;
                }
                uvec4 _97;
                uint _741;
                uint _742;
                bool _743;
                switch (_680)
                {
                    case 6u:
                    {
                        _97 = uvec4(8u);
                        _741 = _729;
                        _742 = 1u;
                        _743 = _730;
                        break;
                    }
                    case 7u:
                    {
                        _97 = uvec4(10u, 10u, 10u, 2u);
                        _741 = _729;
                        _742 = 1u;
                        _743 = _730;
                        break;
                    }
                    case 25u:
                    {
                        _97 = uvec4(16u, 16u, 0u, 0u);
                        _741 = _729;
                        _742 = 1u;
                        _743 = _730;
                        break;
                    }
                    case 26u:
                    {
                        _97 = uvec4(16u);
                        _741 = _729;
                        _742 = 2u;
                        _743 = _730;
                        break;
                    }
                    case 33u:
                    {
                        _97 = uvec4(32u, 0u, 0u, 0u);
                        _741 = _729;
                        _742 = 1u;
                        _743 = _730;
                        break;
                    }
                    case 34u:
                    {
                        _97 = uvec4(32u, 32u, 0u, 0u);
                        _741 = _729;
                        _742 = 2u;
                        _743 = _730;
                        break;
                    }
                    case 35u:
                    {
                        _97 = uvec4(32u);
                        _741 = _729;
                        _742 = 4u;
                        _743 = _730;
                        break;
                    }
                    default:
                    {
                        _741 = 0u;
                        _742 = _90;
                        _743 = true;
                        break;
                    }
                }
                if (_743)
                {
                    _831 = _741;
                    break;
                }
                bool _746 = (_682 & 1u) != 0u;
                bool _748 = (_682 & 2u) != 0u;
                uint _751;
                for (uint _750 = 0u, _753 = 0u; _753 < 4u; _750 = _751, _753++)
                {
                    if (_97[_753] == 0u)
                    {
                        break;
                    }
                    uint _823;
                    if (_97[_753] == 32u)
                    {
                        uint _791;
                        if (_748)
                        {
                            uint _779;
                            if (_746)
                            {
                                _779 = uint(int(_99[_753]));
                            }
                            else
                            {
                                _779 = uint(max(_99[_753], 0.0));
                            }
                            _791 = _779;
                        }
                        else
                        {
                            uint _790;
                            if (_746)
                            {
                                _790 = uint(int(clamp(_99[_753], -1.0, 1.0) * 2147483648.0));
                            }
                            else
                            {
                                _790 = uint(clamp(_99[_753], 0.0, 1.0) * 4294967296.0);
                            }
                            _791 = _790;
                        }
                        _823 = _791;
                    }
                    else
                    {
                        float _804;
                        if (_746)
                        {
                            _804 = float((1u << ((_97[_753] - 1u) & 31u)) - 1u);
                        }
                        else
                        {
                            _804 = float((1u << (_97[_753] & 31u)) - 1u);
                        }
                        float _816;
                        if (_748)
                        {
                            _816 = _99[_753];
                        }
                        else
                        {
                            float _813;
                            if (_746)
                            {
                                _813 = clamp(_99[_753], -1.0, 1.0);
                            }
                            else
                            {
                                _813 = clamp(_99[_753], 0.0, 1.0);
                            }
                            _816 = roundEven(_813 * _804);
                        }
                        _823 = uint(int(_816)) & ((1u << (_97[_753] & 31u)) - 1u);
                    }
                    uint _824 = _750 >> 5u;
                    _98[_824] |= (_823 << ((_750 & 31u) & 31u));
                    _751 = _750 + _97[_753];
                }
                _831 = _742;
                break;
            } while(false);
            bool _838;
            if (!(_831 == 0u))
            {
                _838 = (_678 & 7u) > 3u;
            }
            else
            {
                _838 = true;
            }
            if (_838)
            {
                break;
            }
            uint _841 = _831 * 4u;
            uint _847 = ((floatBitsToUint(_654.x) & 1073741823u) * 4u) + (_672 * _841);
            uvec4 _100[4] = uvec4[](g_UboShared.v[61u], g_UboShared.v[62u], g_UboShared.v[63u], g_UboShared.v[64u]);
            bool _915;
            uint _850 = 0u;
            for (;;)
            {
                if (_850 < 4u)
                {
                    bool _867;
                    if (!(_847 < _100[_850].x))
                    {
                        _867 = (_847 + _841) > (_100[_850].x + _100[_850].y);
                    }
                    else
                    {
                        _867 = true;
                    }
                    if (_867)
                    {
                        _850++;
                        continue;
                    }
                    uint _871 = _100[_850].z + (_847 - _100[_850].x);
                    for (uint _873 = 0u; _873 < _831; _873++)
                    {
                        uint _883 = _678 & 7u;
                        uint _912;
                        do
                        {
                            if (_883 == 2u)
                            {
                                _912 = (((_98[_873] >> 24u) | ((_98[_873] >> 8u) & 65280u)) | ((_98[_873] << 8u) & 16711680u)) | (_98[_873] << 24u);
                                break;
                            }
                            if (_883 == 1u)
                            {
                                _912 = ((_98[_873] >> 8u) & 16711935u) | ((_98[_873] << 8u) & 4278255360u);
                                break;
                            }
                            if (_883 == 3u)
                            {
                                _912 = (_98[_873] >> 16u) | (_98[_873] << 16u);
                                break;
                            }
                            _912 = _98[_873];
                            break;
                        } while(false);
                        g_DkMemExport._m0[(_871 + (_873 * 4u)) >> 2u] = _912;
                    }
                    _915 = true;
                    break;
                }
                else
                {
                    _915 = false;
                    break;
                }
            }
            if (_915)
            {
                break;
            }
            break;
        } while(false);
    }
    gl_Position = _115;
    gl_ClipDistance[0u] = dot(_115, vec4(uintBitsToFloat(g_UboShared.v[93u].x), uintBitsToFloat(g_UboShared.v[93u].y), uintBitsToFloat(g_UboShared.v[93u].z), uintBitsToFloat(g_UboShared.v[93u].w)));
}

