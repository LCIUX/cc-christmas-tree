/* 由 tools/port_tree.py 于 2026-12-09 11:57 生成。源：refs/galaxy-christmas-tree（GitHub zwxll/galaxy-christmas-tree）
   生成命令：python3 tools/port_tree.py     当前仓库在移植版上继续维护。 */
/* ============================================================================
 *  tree-gl.js — 「星河圣诞树」WebGL2 渲染器（零依赖，不用 three.js）
 *
 *  来源：refs/galaxy-christmas-tree（GitHub: zwxll/galaxy-christmas-tree）
 *  本文件由 tools/port_tree.py 从该项目抽取 GLSL 并注入下面的运行时骨架生成，
 *  当前仓库不含生成器，后续渲染逻辑在此文件维护。
 *
 *  移植范围：12 层粒子（12 道波纹同心环 / 四旋臂星盘 / 丝带主螺旋 / 亮边细丝 /
 *  垂落流苏 / 树内体积填充 / 珠光彩球 / 十字星芒 / 背景星 / 雪花 / 前景光斑 /
 *  外圈补充星尘）+ 丝绸绸带网格 + SDF 五角星 + 轻柔细雪 + 1/4 分辨率 3-pass bloom
 *  + 天空底/地面薄雾/暗角/抖动合成。
 *  未移植：MediaPipe 手势、3-2-1 倒计时（u_countdown 恒 -1）、
 *  照片墙/烟花/supabase 分享。
 * ========================================================================== */
(function (global) {
  'use strict';

  /* ===== GLSL（由 tools/port_tree.py 从参考项目抽取并转成 GLSL ES 3.00） ===== */
  const G = {
    TREE_VS: [
      "#version 300 es",
      "precision highp float;",
      "precision highp int;",
      "in vec3 position;",
      "uniform mat4 modelViewMatrix;",
      "uniform mat4 projectionMatrix;",
      "uniform vec3 u_flow;",
      "uniform float u_time;",
      "uniform float u_pixelScale;",
      "uniform float u_sizeBoost;",
      "uniform float u_scatter;",
      "uniform float u_scatterTwist;",
      "uniform float u_textAmount;   // [移植改动 F] 0=星云 1=字已成形",
      "uniform vec3 u_textCenter;    // [移植改动 F] 字的中心（世界系）",
      "uniform float u_textTwist;    // [移植改动 F] 成形途中绕字心旋一下",
      "uniform float u_textScale;    // [v2.5] 手机分栏时整块字缩小（重采样太贵，直接乘）",
      "uniform float u_textWord;     // [v2.20] #sky 矢量字面层接管量：→1 时粒子字亮度归零、彻底退场",
      "uniform float u_countdown;",
      "uniform float u_countdownRestore;",
      "uniform bool u_treeVisible;",
      "uniform bool u_mobile;",
      "uniform bool u_floorVisible;   // [移植改动 B]",
      "uniform highp sampler2D u_digits;",
      "uniform float u_intro;",
      "uniform float u_ice;",
      "uniform vec3 u_iceBlue, u_blush;",
      "uniform vec3 u_palette[5];",
      "uniform vec3 u_skyAtmo;",
      "uniform vec3 u_pulseOrigin;",
      "uniform float u_pulseAge;",
      "uniform float u_pulseStrength;",
      "uniform float u_maxPoint;",
      "uniform float u_floorGain;   // [移植改动 D]",
      "in vec3 aScatterPos;",
      "in vec3 aTextPos;    // [移植改动 F] 文字的局部平面坐标（x 右 / y 上 / z 给一点厚度）",
      "in float aTextSel;   // [移植改动 F] 1 = 这颗粒子归字，0 = 只当星云",
      "in vec3 aColorSpec; // x: 主色调索引(0..4), y: 亮度增益, z: 辅助色混合权重",
      "in float aSize;",
      "in float aPhase;",
      "in float aKind;",
      "in float aSpeed;",
      "",
      "out vec3 v_color;",
      "out float v_text;   // [v2.18] 1=已归字（FS 用实心圆盘画字）",
      "out float v_phase;",
      "out float v_speed;",
      "out float v_rippleBoost;",
      "flat out int v_kind;",
      "",
      "vec2 rot2(vec2 v, float a) {",
      "  float c = cos(a);",
      "  float s = sin(a);",
      "  return mat2(c, -s, s, c) * v;",
      "}",
      "",
      "vec3 resolveRoleColor(float role, float secondaryBlend, float yPos) {",
      "  int idx = int(clamp(floor(role + 0.5), 0.0, 4.0));",
      "  vec3 c0 = u_palette[0];",
      "  vec3 base = c0;",
      "  if (idx == 1) base = u_palette[1];",
      "  else if (idx == 2) base = u_palette[2];",
      "  else if (idx == 3) base = u_palette[3];",
      "  else if (idx == 4) base = u_palette[4];",
      "",
      "  base = mix(base, c0, secondaryBlend * 0.45);",
      "  float crown = smoothstep(7.4, 9.4, yPos);",
      "  return mix(base, c0 * 1.18 + vec3(0.25, 0.16, 0.04), crown * 0.36);",
      "}",
      "",
      "void main() {",
      "  int kind = int(aKind + 0.5);",
      "  bool treeBody = kind == 1 || kind == 2 || kind == 3 || kind == 8 || kind == 11",
      "    || (kind == 10 && position.y >= 0.4);",
      "  bool floorBody = kind == 0 || kind == 6 || kind == 7 || kind == 13 || kind == 14;",
      "  if ((!u_treeVisible && (treeBody || kind == 6)) || (!u_floorVisible && floorBody)) {",
      "    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);",
      "    gl_PointSize = 0.0;",
      "    return;",
      "  }",
      "  vec3 pTree = position;",
      "",
      "  // 1. 树体模式动态（Y-up）",
      "  if (kind == 5 || kind == 12) {",
      "    pTree.y = mod(position.y - u_time * aSpeed + 38.0, 29.0) - 4.0;",
      "    pTree.x += sin(u_time * 0.39 + aPhase) * 0.85;",
      "    pTree.z += cos(u_time * 0.28 + aPhase * 0.81) * 0.48;",
      "  } else if (kind == 1 || kind == 2 || kind == 3 || kind == 7 || kind == 8 || kind == 10 || kind == 11) {",
      "    float spin = u_time * ((pTree.y < 0.40) ? 0.014 : 0.065);",
      "    pTree.xz = rot2(pTree.xz, spin);",
      "    float taper = clamp((9.50 - pTree.y) / 2.5, 0.0, 1.0);",
      "    pTree.xz += 0.012 * taper * vec2(sin(u_time * 1.2 + aPhase), cos(u_time * 1.1 + aPhase));",
      "  } else if (kind == 0 || kind == 13 || kind == 14) {",
      "    pTree.xz = rot2(pTree.xz, u_time * 0.014);",
      "    if (kind == 14) {",
      "      pTree.y += 0.13 * sin(u_time * aSpeed + aPhase);",
      "      pTree.xz += 0.18 * vec2(sin(u_time * 0.19 + aPhase), cos(u_time * 0.17 + aPhase));",
      "    }",
      "  }",
      "",
      "  // 2. 开场自底向上螺旋生长动画",
      "  float introFade = 1.0;",
      "  float introLead = 0.0;",
      "  float introScale = 1.0;",
      "",
      "  if (u_intro < 0.999) {",
      "    if (kind == 4 || kind == 5 || kind == 12) {",
      "      introFade = smoothstep(0.0, 0.22, u_intro);",
      "    } else if (kind == 0 || kind == 6 || kind == 7 || kind == 13 || kind == 14) {",
      "      float rr=length(position.xz);",
      "      float grain=fract(aPhase*11.43);",
      "      float t=u_intro*4.2;",
      "      float rad=clamp(rr/16.,0.,1.);",
      "      float sparkle=smoothstep(.64,1.,grain);",
      "      if(rr<.9){",
      "        introFade=smoothstep(0.,.34,t);",
      "        introScale=.54+.46*smoothstep(.06,.49,t);",
      "      }else{",
      "        float lag=.025+.94*pow(rad,.84)+.08*grain;",
      "        float age=t-lag;",
      "        float wave=exp(-abs(age-.14)*10.);",
      "        float echo=exp(-abs(age-.48)*13.);",
      "        float settle=smoothstep(-.12,.57,age);",
      "        float light=smoothstep(-.105,.12,age);",
      "        pTree.xz*=1.-.16*(1.-settle)+.045*wave;",
      "        pTree.y+=wave*(.12+.36*grain)+echo*.1;",
      "        introFade=light;",
      "        introScale=mix(.57,1.,light);",
      "        introLead=light*(wave*(.88+.93*sparkle)+echo*(.14+.62*sparkle));",
      "      }",
      "    } else {",
      "      // 用粒子高度确定圈数、方位角确定圈内进度，沿原有螺旋逐点显现。",
      "      // 最后一圈逐渐减速，在进场 80% 时到顶，随后补齐尾部粒子。",
      "      float slow = clamp((u_intro - .60) / .20, 0., 1.);",
      "      float rise = min(u_intro, .80) - .065 * slow * slow;",
      "      // 先让地面涟漪展开。负进度避开粒子渐显区，最后一圈前恢复原节奏。",
      "      float delay = .064 * (1. - smoothstep(.136, .60, u_intro));",
      "      float clockP = (rise - .072 - delay) / .663;",
      "      float finish = max(u_intro - .80, 0.);",
      "      float front = clockP * (.78 + .22 * clockP) + finish * (.64 + 6. * finish);",
      "      float h=(position.y-.88)/8.62;",
      "      float f=(atan(position.z,position.x+.000001)-.35)/6.2831853;",
      "      float route=clamp((floor(h*4.85-f+.5)+f)/4.85,0.,1.);",
      "      bool band=kind==1||kind==2;",
      "      float seed=fract(aPhase*5.54);",
      "      float behind=front-route;",
      "      float appear=band ? smoothstep(-.009,.024,behind+.017*(seed-.5))",
      "                        : smoothstep(.055,.26,front-clamp(h,0.,1.)-.067*seed);",
      "      if (appear <= 0.001) {",
      "        gl_Position = vec4(2.0, 2.0, 2.0, 1.0);",
      "        gl_PointSize = 0.0;",
      "        return;",
      "      }",
      "      if(band){",
      "        float loose=1.-smoothstep(.0,.122,behind);",
      "        float across=position.y-(.88+8.62*route);",
      "        float spread=fract(aPhase*16.42)-.5;",
      "        float taper=1.-route;",
      "        pTree.xz*=1.+loose*(.085+.067*spread);",
      "        pTree.y+=loose*(.26*taper-.61*across+.13*spread);",
      "        float trail=exp(-abs(behind-.026)*22.)*(1.-smoothstep(.72,.945,route));",
      "        introFade=appear;",
      "        introScale=mix(.59,1.,appear)*(1.+.23*trail*seed);",
      "        introLead=trail*(.29+1.55*smoothstep(.68,1.,seed));",
      "      }else{",
      "        pTree.xz=rot2(pTree.xz*mix(.84,1.,appear),-.35*(1.-appear));",
      "        pTree.y-=.23*(1.-appear);",
      "        introScale=mix(.48,1.,appear);",
      "        introFade=appear*mix(.48,1.,smoothstep(.66,.91,u_intro));",
      "      }",
      "    }",
      "  }",
      "",
      "  // 仅树身粒子重组。数字随相机朝向排列，保留薄薄一层景深。",
      "  float digitAmount = 0.0;",
      "  float sparkle = 0.0;",
      "  if (u_countdown >= 0.0 && treeBody) {",
      "    float phase = min(u_countdown, 2.999);",
      "    int digit = int(phase);",
      "    float seed = fract(aPhase * 19.431 + aSpeed * 0.391);",
      "    int sampleId = int(seed * 512.0);",
      "    sparkle = fract(aPhase * 37.127 + aSpeed * 5.391);",
      "    float delay = 0.12 * sparkle;",
      "    float fly = smoothstep(delay, delay + 0.56, fract(phase));",
      "    vec2 stroke = texelFetch(u_digits, ivec2(sampleId, digit), 0).rg;",
      "    if (digit > 0) {",
      "      vec2 previous = texelFetch(u_digits, ivec2(sampleId, digit - 1), 0).rg;",
      "      stroke = mix(previous, stroke, fly);",
      "    }",
      "",
      "    float aspect = projectionMatrix[1][1] / projectionMatrix[0][0];",
      "    float scale = mix(5.55, 6.9, smoothstep(0.5, 1.3, aspect));",
      "    float spreadRadius = 0.069 * sqrt(fract(aPhase * 77.75 + aSpeed * 56.33));",
      "    vec2 spread = vec2(cos(aPhase * 12.4), sin(aPhase * 12.4)) * spreadRadius;",
      "    vec3 target = vec3((stroke + spread) * scale, (seed - 0.5) * 0.7);",
      "    target += vec3(cos(aPhase), sin(aPhase * 2.7), sin(aPhase * 1.8)) * sin(fly * 3.14159265) * 0.48;",
      "    vec3 digitPos = vec3(0.0, 5.43, 0.0) + transpose(mat3(modelViewMatrix)) * target;",
      "    digitAmount = (digit == 0 ? fly : 1.0) * (1.0 - u_countdownRestore);",
      "    pTree = mix(pTree, digitPos, digitAmount);",
      "  }",
      "",
      "  // 3. 树 <-> 星云 平滑变形（u_scatter <= 0.001 时直接走快速路径跳过星云运算）",
      "  vec3 p = pTree;",
      "  float morph = 0.0;",
      "  float textAmount = 0.0;   // [移植改动 F]",
      "  if (u_scatter > 0.001) {",
      "    morph = smoothstep(0.0, 1.0, u_scatter);",
      "    if (kind != 4 && kind != 5 && kind != 12) {",
      "      // 星云散开态只保留 75% 粒子，兼顾通透美感与高帧率",
      "      float scatterHash = fract(aPhase * 13.719 + float(kind) * 0.173);",
      "      if (scatterHash > 0.75 && aTextSel < 0.5) {   // [移植改动 F] 归字的粒子不裁",
      "        float keepFade = 1.0 - smoothstep(0.08, 0.55, morph);",
      "        if (keepFade <= 0.001) {",
      "          gl_Position = vec4(2.0, 2.0, 2.0, 1.0);",
      "          gl_PointSize = 0.0;",
      "          return;",
      "        }",
      "        introFade *= keepFade;",
      "        introScale *= mix(0.3, 1.0, keepFade);",
      "      }",
      "    }",
      "    vec3 pScatter = aScatterPos;",
      "    if (kind != 4 && kind != 5 && kind != 12) {",
      "      float sSpin = u_time * 0.025 + aSpeed * 0.02;",
      "      pScatter.xz = rot2(pScatter.xz, sSpin);",
      "      pScatter.y += 0.18 * sin(u_time * 0.7 + aPhase);",
      "    } else if (kind == 5 || kind == 12) {",
      "      pScatter.y = pTree.y;",
      "      pScatter.xz = pTree.xz;",
      "    }",
      "    p = mix(pTree, pScatter, morph);",
      "    if (kind != 4 && kind != 5 && kind != 12) {",
      "      float swirl = sin(morph * 3.14159265) * u_scatterTwist;",
      "      float radialAtten = clamp(length(p.xz) * 0.16, 0.15, 1.45);",
      "      p.xz = rot2(p.xz, swirl * radialAtten);",
      "    }",
      "  }",
      "",
      "  // 3b. [移植改动 F] 星云 -> 文字：接在散开之后，所以字是\"从星云里浮出来\"的",
      "  if (u_textAmount > 0.001 && aTextSel > 0.5) {",
      "    textAmount = smoothstep(0.0, 1.0, u_textAmount);",
      "    vec3 tLocal = aTextPos * u_textScale;   // [v2.5] 分栏缩小：等比缩，笔画不歪",
      "    float tSwirl = sin(textAmount * 3.14159265) * u_textTwist;   // 途中旋、到位归零",
      "    tLocal.xy = rot2(tLocal.xy, tSwirl * 0.10);",
      "    vec3 tWorld = u_textCenter + transpose(mat3(modelViewMatrix)) * tLocal;",
      "    p = mix(p, tWorld, textAmount);",
      "  }",
      "",
      "  // 4. 点击 / 捏合触发的 3D 星光脉冲波纹",
      "  v_rippleBoost = introLead;",
      "  if (u_pulseStrength > 0.001 && kind != 4 && kind != 5 && kind != 12) {",
      "    vec3 diff = p - u_pulseOrigin;",
      "    float dist = length(diff);",
      "    float waveRadius = u_pulseAge * 13.0;",
      "    float band = exp(-pow((dist - waveRadius) * 0.72, 2.0));",
      "    float env = exp(-u_pulseAge * 1.45) * u_pulseStrength;",
      "    float wave = band * env;",
      "    vec3 pushDir = dist > 0.001 ? diff / dist : vec3(0.0, 1.0, 0.0);",
      "    p += pushDir * wave * 0.36;",
      "    v_rippleBoost += wave * 1.55;",
      "  }",
      "",
      "  // 4b. 丝带粒子同步流光脉冲",
      "  if ((kind == 1 || kind == 2) && u_intro > 0.85 && morph < 0.85) {",
      "    float h = (position.y-.88)/8.62;",
      "    float f = (atan(position.z,position.x+.000001)-.35)/6.2831853;",
      "    float path = (floor(h*4.85-f+.5)+f)/4.85;",
      "    float gap = u_flow.x-path;",
      "    float head = exp(-pow(abs(gap)/(gap<0. ? .013:.025),2.));",
      "    float wake = smoothstep(.0,.02,gap)*exp(-max(gap,0.)*17.);",
      "    float fleck = smoothstep(.64,1.,fract(aPhase*8.76))*pow(.5+.5*sin(u_time*9.+aPhase*47.),3.);",
      "    float energy = (head*(kind==2 ? 1.45:.86) + wake*(.21+1.7*fleck));",
      "    v_rippleBoost += energy*u_flow.y*(1.-smoothstep(.0,.53,morph));",
      "  }",
      "",
      "  vec4 mvPos = modelViewMatrix * vec4(p, 1.0);",
      "  vec4 clip = projectionMatrix * mvPos;",
      "  gl_Position = clip;",
      "",
      "  float sz = aSize * u_pixelScale * u_sizeBoost * introScale / max(clip.w, 0.1);",
      "  if (kind == 6) sz *= 1.0 + 0.11 * sin(u_time * 3.4 + aPhase);",
      "  else if (kind == 0) sz *= 1.36;",
      "  else if (kind == 13) sz *= 1.15;",
      "  else if (kind == 1) sz *= 1.12;",
      "  else if (kind == 5) sz *= 1.25;",
      "",
      "  if (v_rippleBoost > 0.01) sz *= 1.0 + min(0.55, v_rippleBoost * 0.30);",
      "",
      "  float maxSize = (kind == 6) ? 96.0",
      "    : ((kind == 12) ? 52.0",
      "    : ((kind == 5) ? 16.0",
      "    : ((kind == 13) ? 10.0",
      "    : ((kind == 11 || kind == 10) ? 24.0",
      "    : ((kind == 4 || kind == 7) ? 9.0 : 12.0)))));",
      "  gl_PointSize = clamp(sz, 1.5, min(maxSize, u_maxPoint));   // [移植改动 A]",
      "",
      "  vec3 col = resolveRoleColor(aColorSpec.x, aColorSpec.z, p.y) * aColorSpec.y * introFade;",
      "  // 散开只改变位置，只有聚成文字的粒子才逐渐让出主题色。",
      "  float particleIce = u_ice * (1.0 - textAmount);",
      "  if (particleIce > 0.0) {",
      "    if (!treeBody) {",
      "      float seed = fract(aPhase * 13.73);",
      "      float stripe = seed - .5;",
      "      if (floorBody || kind == 10) {",
      "        float radius = length(position.xz);",
      "        float angle = atan(position.z,position.x+0.00001);",
      "        stripe = cos(2.0*(angle - radius*.33)) + 1.35*(seed-.5);",
      "      }",
      "      vec3 sparkle = stripe > -.035 ? u_iceBlue : u_blush;",
      "      if (fract(aPhase*71.93)<.13) sparkle = vec3(3.15,3.08,3.10)*(1.+.38*pow(.5+.5*sin(u_time*1.8+aPhase*7.),6.));",
      "      col = mix(col, sparkle * aColorSpec.y * introFade * (floorBody ? .76 : .84), particleIce);",
      "    }",
      "    if (treeBody) {",
      "      float across = sin((position.y-.88)*3.5352+.35-atan(position.z,position.x+0.00001));",
      "      vec3 pearl = across > .02 ? u_blush : u_iceBlue;",
      "      if (u_mobile) {",
      "        float luma = dot(pearl, vec3(.299, .587, .114));",
      "        pearl = mix(vec3(luma), pearl, 1.08);",
      "      }",
      "      float accent = fract(aPhase*21.52);",
      "      if (accent < .03) {",
      "        float gleam = pow(.5+.5*sin(u_time*(1.65+.56*fract(aPhase*15.))+aPhase*11.),8.);",
      "        pearl = vec3(3.78,2.53,1.19)*(.92+1.45*gleam);",
      "      } else if (accent < .16) pearl = vec3(3.15,3.04,3.06);",
      "      col = mix(col, pearl * aColorSpec.y * introFade, particleIce);",
      "    }",
      "  }",
      "  if (kind == 0 || kind == 6 || kind == 7 || kind == 13 || kind == 14) col *= u_floorGain;   // [移植改动 D]",
      "",
      "  // 利用 modelViewMatrix 第 2 列 + 第 4 列直接求轴心 clip.w，避免额外矩阵乘法",
      "  vec4 axisClip = projectionMatrix * vec4(modelViewMatrix[3].xyz + modelViewMatrix[1].xyz * p.y, 1.0);",
      "  float facing = clamp((axisClip.w - clip.w) / max(length(p.xz), 0.05), -1.0, 1.0);",
      "",
      "  if (kind == 1 || kind == 2 || kind == 8) {",
      "    col *= mix(0.48 + 0.52 * smoothstep(-0.65, 0.65, facing), 1.0, morph * 0.65);",
      "  } else if (kind == 3 || kind == 11) {",
      "    col *= mix(0.78 + 0.22 * smoothstep(-0.65, 0.65, facing), 1.0, morph * 0.65);",
      "  }",
      "",
      "  // 大气透视：远端粒子略暗并向主题夜空色调融合，增强空间纵深感",
      "  if (kind != 4 && kind != 6) {",
      "    float depthNorm = clamp((clip.w - 8.0) / 28.0, 0.0, 1.0);",
      "    float depthAtten = mix(1.12, 0.72, depthNorm);",
      "    float luma = dot(col, vec3(0.299, 0.587, 0.114));",
      "    vec3 atmoTint = vec3(luma) * 0.82 + u_skyAtmo * 14.0;",
      "    col = mix(col, atmoTint, depthNorm * 0.22) * depthAtten;",
      "  }",
      "  // 手机端仅降低树身的亮度补偿，散入照片星云时恢复原亮度。",
      "  if (u_mobile && treeBody) col *= mix(.80, 1., smoothstep(0., .35, morph));",
      "",
      "  // 保留树脚内六圈光纹，外盘和画面底缘的星尘柔和渐暗。",
      "  if (kind == 0 || kind == 13 || kind == 14 || kind == 7 || (kind == 10 && position.y < 0.4)) {",
      "    float outer = smoothstep(6.8, 13.0, length(position.xz));",
      "    float foreground = smoothstep(0.35, 1.0, -clip.y / max(clip.w, 0.1));",
      "    col *= 1.0 - outer * (0.32 + 0.14 * foreground) * (1.0 - morph);",
      "  }",
      "  float digitLight = digitAmount * (1.0 - morph);",
      "  if (digitLight > 0.0) {",
      "    float glint = pow(sparkle, 8.0);",
      "    vec3 gold = vec3(1.0, 0.81, 0.49);",
      "    col = mix(col, gold * (0.18 + 3.0 * glint), digitLight);",
      "    float digitSize = mix(2.25, 6.7, glint) * clamp(u_pixelScale / 850.0, 0.92, 1.40);",
      "    gl_PointSize = mix(gl_PointSize, digitSize, digitLight);",
      "    v_rippleBoost *= 1.0 - digitLight;",
      "  }",
      "  v_text = textAmount;",
      "  if (textAmount > 0.0) {   // [v2.18] 字比星云亮，但点径统一、亮度恒定，笔画边界才利落",
      "    vec3 tWarm = vec3(1.0, 0.95, 0.88);",
      "    col = mix(col, tWarm * (0.9 - 0.9 * u_textWord), textAmount * 0.95);",
      "    col *= 1.0 - u_textWord;",
      "    float tSize = 2.4 * clamp(u_pixelScale / 850.0, 0.9, 1.45) * u_textScale;",
      "    // [v2.15] 点径必须跟 u_textScale 同比例：位置放大 k 倍而点径不变，覆盖密度按 k^2 掉，",
      "    // 笔画散成点阵（\"第三页字糊\"的根因）；同比例缩放后就是 scale=1 那版的等比放大，观感一致",
      "    gl_PointSize = mix(gl_PointSize, min(tSize, u_maxPoint), textAmount);",
      "  }",
      "  if (kind == 4 || kind == 5) {",
      "    float diameter = min(u_maxPoint, sqrt(gl_PointSize * gl_PointSize + 5.0));",
      "    float ratio = gl_PointSize / diameter;",
      "    col *= ratio * ratio;",
      "    gl_PointSize = diameter;",
      "  }",
      "  v_color = col;",
      "  v_phase = aPhase;",
      "  v_speed = aSpeed;",
      "  v_kind = digitLight > 0.5 ? 1 : kind;",
      "}",
      ""
    ].join("\n"),
    TREE_FS: [
      "#version 300 es",
      "precision highp float;",
      "precision highp int;",
      "uniform float u_time;",
      "uniform float u_densityNormalizer;",
      "uniform vec3 u_starCore;",
      "",
      "in vec3 v_color;",
      "in float v_text;   // [v2.18] 同 VS 的 out",
      "in float v_phase;",
      "in float v_speed;",
      "in float v_rippleBoost;",
      "flat in int v_kind;",
      "",
      "out vec4 fragColor;",
      "",
      "void main() {",
      "  vec2 p = gl_PointCoord * 2.0 - 1.0;",
      "  float rr = dot(p, p);",
      "  if (rr > 1.0) discard;",
      "",
      "  float glow = 0.0;",
      "  float gain = 0.46;",
      "  float pulse = 0.84 + 0.16 * sin(u_time * (1.5 + v_speed) + v_phase * 7.2);",
      "",
      "  // 高占比圆点粒子的快速合并路径（避免深层分支发散）",
      "  if (v_kind <= 3 || v_kind == 8 || v_kind == 13 || v_kind == 14) {",
      "    float expK = (v_kind == 2) ? 18.0 : ((v_kind == 0) ? 15.0 : 13.0);",
      "    float haloK = (v_kind == 8) ? 0.045 : ((v_kind == 1) ? 0.035 : 0.018);",
      "    glow = 0.92 * exp(-rr * expK) + haloK * exp(-rr * 2.8);",
      "    if (v_kind == 1) gain = 0.34;",
      "    else if (v_kind == 2) gain = 0.38;",
      "    else if (v_kind == 3) gain = 0.42;",
      "    else if (v_kind == 8) gain = 0.33;",
      "    else if (v_kind == 13) gain = 0.72;",
      "    else if (v_kind == 14) gain = 0.76;",
      "  } else if (v_kind == 4) {",
      "    glow = 0.90 * exp(-rr * 12.0) + 0.018 * exp(-rr * 3.0);",
      "    pulse = 0.70 + 0.30 * pow(0.5 + 0.5 * sin(u_time * 2.3 + v_phase * 6.8), 3.0);",
      "    gain = 1.05;",
      "  } else if (v_kind == 5) {",
      "    glow = (0.75 * exp(-rr * 10.0) + 0.044 * exp(-rr * 3.4)) * (1. - smoothstep(.56,1.,rr));",
      "    gain = 0.58;",
      "  } else if (v_kind == 7 || v_kind == 10) {",
      "    float sharp = (v_kind == 10) ? 30.0 : 24.0;",
      "    float crossRay = exp(-abs(p.x) * sharp) * exp(-abs(p.y) * 2.6)",
      "                   + exp(-abs(p.y) * sharp) * exp(-abs(p.x) * 2.6);",
      "    glow = 1.05 * exp(-rr * (v_kind == 10 ? 35.0 : 25.0)) + (v_kind == 10 ? 0.20 : 0.075) * crossRay;",
      "    if (v_kind == 10) {",
      "      pulse = 0.35 + 0.65 * pow(0.5 + 0.5 * sin(u_time * (1.4 + v_speed) + v_phase), 5.0);",
      "      gain = 1.12;",
      "    } else {",
      "      gain = 0.88;",
      "    }",
      "  } else if (v_kind == 11) {",
      "    glow = 0.95 * exp(-rr * 9.0) + 0.07 * exp(-rr * 2.7);",
      "    pulse = 0.80 + 0.20 * sin(u_time * (1.1 + v_speed) + v_phase);",
      "    gain = 0.80;",
      "  } else if (v_kind == 12) {",
      "    glow = 0.25 * (1.0 - smoothstep(0.55, 1.0, sqrt(rr))) + 0.18 * exp(-rr * 3.0);",
      "    pulse = 0.95 + 0.05 * sin(u_time * 1.3 + v_phase);",
      "    gain = 0.45;",
      "  } else {",
      "    glow = 0.95 * exp(-rr * 7.0) + 0.025 * exp(-rr * 2.0);",
      "    pulse = 0.95 + 0.05 * sin(u_time * 1.3 + v_phase);",
      "    gain = 0.75;",
      "  }",
      "",
      "  if (v_text > 0.001) {   // [v2.18] 笔画专用：平顶圆盘 + 窄 AA，去脉冲闪烁、去种类增益差异",
      "    float d = sqrt(rr);",
      "    float disc = 1.0 - smoothstep(0.72, 1.0, d);   // 实心核 0.72R，边缘只留 1/4 圈过渡",
      "    glow = mix(glow, disc, v_text);",
      "    pulse = mix(pulse, 1.0, v_text);",
      "    gain = mix(gain, 1.0, v_text);",
      "  }",
      "  vec3 emission = v_color * glow;",
      "  if (v_kind == 11) {",
      "    emission += vec3(1.0, 0.94, 0.95) * 0.50 * exp(-rr * 40.0) * (1.0 - v_text);   // 字不带白心",
      "  }",
      "  if (v_rippleBoost > 0.01) {",
      "    emission += (u_starCore * 0.12 + v_color * 0.72) * glow * v_rippleBoost;",
      "  }",
      "",
      "  float normalization = (v_kind == 6) ? 1.0 : u_densityNormalizer;",
      "  fragColor = vec4(emission * pulse * gain * normalization, 1.0);",
      "}",
      ""
    ].join("\n"),
    STAR_VS: [
      "#version 300 es",
      "precision highp float;",
      "precision highp int;",
      "in vec3 position;",
      "uniform mat4 modelViewMatrix;",
      "uniform mat4 projectionMatrix;",
      "uniform float u_time;",
      "uniform float u_pixelScale;",
      "uniform float u_scatter;",
      "uniform float u_intro;",
      "uniform float u_countdownVisibility;",
      "uniform float u_starMax;",
      "",
      "out float v_flash;",
      "",
      "void main() {",
      "  float morph = smoothstep(0.0, 1.0, u_scatter);",
      "  vec3 p = mix(position, vec3(0.0, 5.1, 0.0), morph);",
      "",
      "  float starP = smoothstep(0.75, 0.965, u_intro) * u_countdownVisibility;",
      "  v_flash = starP;",
      "  if (starP <= 0.001) {",
      "    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);",
      "    gl_PointSize = 0.0;",
      "    return;",
      "  }",
      "",
      "  float pop = starP * (1.0 + 0.34 * sin(starP * 3.14159265));",
      "  vec4 clip = projectionMatrix * modelViewMatrix * vec4(p, 1.0);",
      "  gl_Position = clip;",
      "  float sz = 1.62 * 2.15 * u_pixelScale * pop / max(clip.w, 0.1);",
      "  gl_PointSize = clamp(sz, 2.0, u_starMax);   // [移植改动 A]",
      "}",
      ""
    ].join("\n"),
    STAR_FS: [
      "#version 300 es",
      "precision highp float;",
      "precision highp int;",
      "uniform float u_time;",
      "uniform vec3 u_starBody;",
      "uniform vec3 u_starCore;",
      "uniform float u_opacity;",
      "uniform bool u_depthOnly;",
      "",
      "in float v_flash;",
      "out vec4 fragColor;",
      "",
      "float star5_sdf(vec2 p) {",
      "  const vec2 v[10] = vec2[10](",
      "    vec2(0.00000000, 1.00000000),",
      "    vec2(0.27038122, 0.37214782),",
      "    vec2(0.95105652, 0.30901699),",
      "    vec2(0.43748599, -0.14214782),",
      "    vec2(0.58778525, -0.80901699),",
      "    vec2(0.00000000, -0.46000000),",
      "    vec2(-0.58778525, -0.80901699),",
      "    vec2(-0.43748599, -0.14214782),",
      "    vec2(-0.95105652, 0.30901699),",
      "    vec2(-0.27038122, 0.37214782)",
      "  );",
      "  p /= 0.83;",
      "  float d2 = 100.0;",
      "  bool inside = false;",
      "  for (int i = 0; i < 10; ++i) {",
      "    vec2 a = v[i];",
      "    vec2 b = v[(i + 1) % 10];",
      "    vec2 e = b - a;",
      "    vec2 w = p - a;",
      "    vec2 nearest = w - e * clamp(dot(w, e) / dot(e, e), 0.0, 1.0);",
      "    d2 = min(d2, dot(nearest, nearest));",
      "    if ((a.y > p.y) != (b.y > p.y)) {",
      "      float crossingX = a.x + (p.y - a.y) * (b.x - a.x) / (b.y - a.y);",
      "      if (p.x < crossingX) inside = !inside;",
      "    }",
      "  }",
      "  return 0.83 * sqrt(d2) * (inside ? -1.0 : 1.0);",
      "}",
      "",
      "void main() {",
      "  if (v_flash <= 0.001) discard;",
      "  vec2 pointCoord = gl_PointCoord * 2.0 - 1.0;",
      "  vec2 p = vec2(pointCoord.x, -pointCoord.y) * 2.15;",
      "  float sd = star5_sdf(p) - .006;",
      "  if (u_depthOnly) {",
      "    if (sd > 0.0) discard;",
      "    fragColor = vec4(0.0);",
      "    return;",
      "  }",
      "  float aa = max(fwidth(sd), 0.006);",
      "  float coverage = 1.0 - smoothstep(-aa, aa, sd);",
      "  float center = exp(-dot(p, p) * 6.0);",
      "  vec3 body = mix(u_starBody, u_starCore, center) * coverage * .22;   // [移植改动 G]",
      "",
      "  float r = length(p);",
      "  float ang = atan(p.y, p.x);",
      "  float raysPrimary = pow(abs(cos((ang - u_time * 0.12) * 2.0)), 18.0) * exp(-r * 1.45);",
      "  float raysSecondary = pow(abs(cos((ang + u_time * 0.08 + 0.785398) * 2.0)), 26.0) * exp(-r * 1.95) * 0.58;",
      "  float flare = exp(-abs(p.y) * 22.0) * exp(-abs(p.x) * 1.35) * (0.28 + 0.06 * sin(u_time * 2.3));",
      "  float edgeFade = (1.0 - smoothstep(1.60, 2.10, r)) * (1.0 - smoothstep(1.70, 2.10, abs(p.x)));",
      "",
      "  float halo = exp(-max(sd, 0.0) * 7.0) * (1.0 - coverage) * 0.34;",
      "  vec3 glow = (u_starBody * 0.36 + vec3(0.14)) * halo;",
      "  glow += (u_starCore * 0.11) * exp(-dot(p, p) * 3.0) * (1.0 - coverage);",
      "  glow += (u_starBody * 0.24 + u_starCore * 0.08) * (raysPrimary + raysSecondary);",
      "  glow += (u_starCore * 0.14 + u_starBody * 0.22) * flare;",
      "  glow *= edgeFade;",
      "  float pulse = (0.96 + 0.04 * sin(u_time * 1.7)) * v_flash;",
      "  fragColor = vec4((body + glow) * pulse * u_opacity, 1.0);",
      "}",
      ""
    ].join("\n"),
    SNOW_VS: [
      "#version 300 es",
      "precision highp float;",
      "precision highp int;",
      "in vec3 position;",
      "uniform mat4 modelViewMatrix;",
      "uniform mat4 projectionMatrix;",
      "uniform float u_time;",
      "uniform float u_pixelScale;",
      "uniform float u_intro;",
      "in float aSize;",
      "in float aPhase;",
      "in float aSpeed;",
      "in float aSpin;",
      "",
      "uniform float u_scatter;",
      "uniform float u_maxPoint;",
      "out float v_warmth;",
      "out float v_defocus;",
      "out float v_rot;",
      "out float v_alpha;",
      "out float v_phase;",
      "",
      "void main() {",
      "  vec3 p = position;",
      "  float f=fract(aPhase*13.259);",
      "  float wind=.19*u_time+.74*sin(.62*u_time+position.z*.115)+.23*sin(1.2*u_time+position.z*.17);",
      "  float orbit=aPhase+u_time*(.93+f*.98)+.27*sin(.85*u_time+aPhase);",
      "  float sway=.12+.38*f;",
      "  p.y=mod(position.y-u_time*aSpeed+.21*cos(orbit)+.11*sin(.78*u_time+aPhase)+30.,24.)-2.5;",
      "  p.x=mod(position.x+wind+sway*sin(orbit)+14.,28.)-14.;",
      "  p.z=position.z+.46*cos(orbit*.83)+.29*sin(.55*u_time+position.x*.2);",
      "  vec4 clip = projectionMatrix * modelViewMatrix * vec4(p, 1.0);",
      "  gl_Position = clip;",
      "",
      "  // 靠近树冠时，让雪粒多带一点树身的颜色。",
      "  float treeY = clamp(p.y, 0.88, 9.5);",
      "  float radius = 3.72 * (1.0 - (treeY - 0.88) / (9.5 - 0.88));",
      "  float gap = length(vec2(max(length(p.xz) - radius, 0.0), p.y - treeY));",
      "  v_warmth = (1.0 - smoothstep(0.5, 7.0, gap)) * (1.0 - u_scatter)",
      "    * smoothstep(0.4, 0.86, u_intro);",
      "  v_defocus = 1.0 - smoothstep(10.5, 21., clip.w);",
      "",
      "  float wrapFade = smoothstep(-2.3, 0.4, p.y)",
      "    * (1.0 - smoothstep(18.5, 21.3, p.y))",
      "    * smoothstep(3.5, 7.5, clip.w);",
      "  float introFade = smoothstep(0.18, 0.55, u_intro);",
      "  v_alpha = wrapFade * introFade * (1.0 - smoothstep(12.5, 14.0, abs(p.x)));",
      "  v_rot = aPhase + u_time * aSpin + .42*sin(orbit);",
      "  v_phase = aPhase;",
      "",
      "  gl_PointSize = min(clamp(aSize*(1.+.22*v_defocus) / max(clip.w, 0.1), 0.006, 0.067) * u_pixelScale, u_maxPoint);   // [移植改动 A]",
      "}",
      ""
    ].join("\n"),
    SNOW_FS: [
      "#version 300 es",
      "precision highp float;",
      "precision highp int;",
      "uniform float u_time;",
      "uniform float u_ice;",
      "uniform vec3 u_iceBlue, u_blush;",
      "",
      "in float v_warmth;",
      "in float v_defocus;",
      "in float v_rot;",
      "in float v_alpha;",
      "in float v_phase;",
      "out vec4 fragColor;",
      "",
      "void main(){",
      " vec2 uv=gl_PointCoord*2.-1.;",
      " float r=length(uv);",
      " if(r>1.||v_alpha<.001)discard;",
      " float t=u_time;",
      " float seed=fract(7.13*v_phase);",
      " vec3 tint=mix(u_iceBlue/2.85,u_blush/2.85,smoothstep(.37,.62,seed));",
      " tint=mix(mix(vec3(1.,.74,.53),vec3(1.,.84,.95),seed),tint,u_ice);",
      " float rot=v_rot;",
      " vec2 q=mat2(cos(rot),-sin(rot),sin(rot),cos(rot))*uv;",
      " float tilt=.5+.5*sin(v_phase*3.+t*(1.42+.6*seed));",
      " float blur=v_defocus;",
      " q.y*=1.+(.09+.35*tilt)*(1.-blur);",
      " float dist=dot(q,q);",
      " float core=exp(-dist*mix(16.,6.,blur));",
      " float mist=exp(-dist*4.8);",
      " float shine=.82+.13*tilt+.05*sin(v_phase+t*.78);",
      " vec3 snow=mix(vec3(.96,.98,1.),tint,.24+.29*v_warmth+.13*blur);",
      " vec3 col=snow*(core*(.79-.66*blur)+mist*.12)*shine;",
      " fragColor=vec4(col*v_alpha*(1.-smoothstep(.82,1.,r)),1.);",
      "}"
    ].join("\n"),
    RIB_VS:  [
      "#version 300 es",
      "precision highp float;",
      "precision highp int;",
      "in vec3 position;",
      "uniform mat4 modelViewMatrix;",
      "uniform mat4 projectionMatrix;",
      "uniform float u_time;",
      "in float aEdge;",
      "in float aProgress;",
      "",
      "out float v_track;",
      "out float v_edge;",
      "out float v_progress;",
      "out float v_facing;",
      "",
      "void main() {",
      "  vec3 p = position;",
      "  float a = u_time * 0.065;",
      "  float c = cos(a);",
      "  float s = sin(a);",
      "  p.xz = mat2(c, -s, s, c) * p.xz;",
      "",
      "  vec4 mvPos = modelViewMatrix * vec4(p, 1.0);",
      "  vec4 clip = projectionMatrix * mvPos;",
      "  gl_Position = clip;",
      "",
      "  vec4 axisClip = projectionMatrix * vec4(modelViewMatrix[3].xyz + modelViewMatrix[1].xyz * p.y, 1.0);",
      "  v_facing = clamp((axisClip.w - clip.w) / max(length(p.xz), 0.05), -1.0, 1.0);",
      "  v_track = gl_VertexID < 1800 ? 1. : 0.;",
      "  v_edge = aEdge;",
      "  v_progress = aProgress;",
      "}",
      ""
    ].join("\n"),
    RIB_FS:  [
      "#version 300 es",
      "precision highp float;",
      "precision highp int;",
      "uniform float u_time;",
      "uniform float u_scatter;",
      "uniform float u_intro;",
      "uniform vec3 u_flow;",
      "in float v_track;",
      "uniform vec3 u_ribbonColor;",
      "",
      "in float v_edge;",
      "in float v_progress;",
      "in float v_facing;",
      "",
      "out vec4 fragColor;",
      "",
      "void main() {",
      "  float fadeScatter = 1.0 - smoothstep(0.0, 0.48, u_scatter);",
      "  if (fadeScatter <= 0.001) discard;",
      "",
      "  float ribbonFront = smoothstep(0.14, 0.78, u_intro);",
      "  float reveal = 1.0 - smoothstep(ribbonFront - 0.06, ribbonFront + 0.01, v_progress);",
      "  if (reveal <= 0.001) discard;",
      "",
      "  float center = pow(max(0.0, 1.0 - abs(v_edge)), 0.80);",
      "  float shimmer = 0.84 + 0.16 * sin(v_progress * 200.0 - u_time * 1.6);",
      "  float envelope = smoothstep(0.0, 0.018, v_progress) * (1.0 - smoothstep(0.97, 1.0, v_progress));",
      "  float depth = 0.48 + 0.52 * smoothstep(-0.65, 0.65, v_facing);",
      "",
      "  float leadGlow = exp(-pow((v_progress - ribbonFront) * 18.0, 2.0)) * (1.0 - smoothstep(0.74, 0.86, u_intro));",
      "",
      "  float gap = u_flow.x-v_progress;",
      "  float tail = smoothstep(0.,.02,gap)*exp(-max(gap,0.)*16.);",
      "  float core = exp(-pow(abs(gap)/(gap<0. ? .010:.021),2.));",
      "  float comet = (2.7*core+.95*tail)*v_track*u_flow.y*fadeScatter*envelope;",
      "  float intensity = 0.048 * center * shimmer * envelope * fadeScatter * reveal;",
      "  vec3 col = u_ribbonColor * depth * intensity",
      "           + u_ribbonColor * leadGlow * center * 0.18",
      "           + (u_ribbonColor * 0.16 + vec3(0.08, 0.07, 0.05)) * comet * center * depth;",
      "",
      "  fragColor = vec4(col, intensity + leadGlow * 0.08 + comet * center * 0.06);",
      "}",
      ""
    ].join("\n"),
    POST_FS_EXTRACT:   [
      "#version 300 es",
      "precision highp float;",
      "precision highp int;",
      "uniform sampler2D u_scene;",
      "uniform float u_threshold;",
      "in vec2 vUv;",
      "",
      "out vec4 fragColor;",
      "",
      "void main() {",
      "  vec3 c = texture(u_scene, vUv).rgb;",
      "  fragColor = vec4(max(c - vec3(u_threshold), vec3(0.0)), 1.0);",
      "}",
      ""
    ].join("\n"),
    POST_FS_BLUR:      [
      "#version 300 es",
      "precision highp float;",
      "precision highp int;",
      "uniform sampler2D u_tex;",
      "uniform vec2 u_step;",
      "in vec2 vUv;",
      "",
      "out vec4 fragColor;",
      "",
      "void main() {",
      "  vec3 c = texture(u_tex, vUv).rgb * 0.2270270;",
      "  c += texture(u_tex, vUv + u_step * 1.3846154).rgb * 0.3162162;",
      "  c += texture(u_tex, vUv - u_step * 1.3846154).rgb * 0.3162162;",
      "  c += texture(u_tex, vUv + u_step * 3.2307692).rgb * 0.0702703;",
      "  c += texture(u_tex, vUv - u_step * 3.2307692).rgb * 0.0702703;",
      "  fragColor = vec4(c, 1.0);",
      "}",
      ""
    ].join("\n"),
    POST_FS_COMPOSITE: [
      "#version 300 es",
      "precision highp float;",
      "precision highp int;",
      "uniform sampler2D u_scene;",
      "uniform sampler2D u_bloom;",
      "uniform float u_bloomStrength;",
      "uniform float u_exposure;",
      "uniform float u_aspect;",
      "uniform vec3 u_skyBase;",
      "uniform vec3 u_skyGlow;",
      "uniform vec3 u_floorHaze;",
      "uniform float u_time;",
      "uniform float u_dark;   // [移植改动 C]",
      "in vec2 vUv;",
      "",
      "out vec4 fragColor;",
      "",
      "void main() {",
      "  vec3 hdr = texture(u_scene, vUv).rgb",
      "           + texture(u_bloom, vUv).rgb * u_bloomStrength;",
      "  vec3 color = vec3(1.0) - exp(-max(hdr, vec3(0.0)) * u_exposure);",
      "  color = pow(color, vec3(1.04));",
      "",
      "  vec2 uv = (vUv - 0.5) * vec2(u_aspect, 1.0);",
      "  vec3 sky = u_skyBase + u_skyGlow * exp(-dot(uv, uv) * 1.3);",
      "  vec2 floorCloud = uv - vec2(0.0, -0.34);",
      "  float haze = exp(-((floorCloud.x * floorCloud.x) / 0.21 + (floorCloud.y * floorCloud.y) / 0.045));",
      "  sky += u_floorHaze * haze;",
      "",
      "  float vig = 1.0 - 0.24 * smoothstep(0.28, 1.32, length(uv));",
      "  vec3 finalCol = (color + sky) * vig;",
      "  float ign = fract(52.9829189 * fract(dot(gl_FragCoord.xy + fract(u_time * 13.7) * 64.0, vec2(0.06711056, 0.00583715))));",
      "  finalCol += (ign - 0.5) * (1.35 / 255.0);",
      "    finalCol *= mix(0.06, 1.0, clamp(u_dark, 0.0, 1.0));   // [移植改动 C]",
      "  fragColor = vec4(max(finalCol, vec3(0.0)), 1.0);",
      "}",
      ""
    ].join("\n")
  };

  /* 全屏四边形顶点着色器（自己写，代替 three 注入的 uv/position） */
  const QUAD_VS = `#version 300 es
precision highp float;
in vec2 aPos;
out vec2 vUv;
void main(){
  vUv = aPos * 0.5 + 0.5;
  gl_Position = vec4(aPos, 0.0, 1.0);
}`;

  /* ===== [v2.7] 树顶星点云（用户要求"星星用粒子来做"） =====
     源项目的星体是 1 个点的 SDF 精灵；这里把五角星轮廓与内部采样成一簇点精灵，
     星面用 u_camR/u_camU 铺到世界系里（永远正对相机，和 SDF 精灵同一个朝向）。
     SDF 精灵保留为星心 + 星芒 + 光晕，星体亮度在 port_tree 的移植改动 G 里压到 0.22。 */
  const STAR_SHAPE = [
    [0, 1], [0.27038122, 0.37214782], [0.95105652, 0.30901699], [0.43748599, -0.14214782],
    [0.58778525, -0.80901699], [0, -0.46], [-0.58778525, -0.80901699], [-0.43748599, -0.14214782],
    [-0.95105652, 0.30901699], [-0.27038122, 0.37214782]
  ];

  const STARPART_VS = `#version 300 es
precision highp float;
uniform mat4 projectionMatrix, modelViewMatrix;
uniform vec3 u_flow;
uniform float u_time, u_pixelScale, u_intro, u_scatter, u_shakeAge;
uniform vec3 u_crown, u_camR, u_camU, u_starBody, u_starCore;
uniform float u_progress;
uniform vec3 u_iceBlue, u_blush;
uniform int u_echo;
in vec2 aStar; in vec3 aHeart; in float aPhase; in float aSize;
out vec3 v_color; out float v_life;
void main(){
  float starP = smoothstep(0.75, 0.965, u_intro);
  if (starP <= 0.001) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0); gl_PointSize = 0.0;
    v_color = vec3(0.0); v_life = 0.0; return;
  }
  float morph = smoothstep(0.0, 1.0, u_scatter);
  vec3 c = mix(u_crown, vec3(0.0, 5.1, 0.0), morph);   // 与 SDF 星的 scatter 落点一致
  /* [v2.7.2] 汇聚包络：文字模式 scatter→1 时星点缩没，且随 morph 收向中心；收回成树时
     再随 scatter→0 摊回完整星形——和树本体同一条散/聚节奏，不再乍现。 */
  float conv = 1.0 - smoothstep(0.02, 0.55, u_scatter);
  float pop = starP * (1.0 + 0.34 * sin(starP * 3.14159265)) * conv;
  /* 振动：星刚展示完先抖一阵（约 1.2s 衰减），之后留一层细颤 */
  float vib = 0.0;
  if (u_shakeAge >= 0.0) vib = 0.10 * exp(-u_shakeAge * 2.2) + 0.006;
  float fx = sin(u_time * 23.0 + aPhase * 6.28318) + 0.55 * sin(u_time * 37.0 + aPhase * 12.566);
  float fy = cos(u_time * 19.0 + aPhase * 6.28318) + 0.55 * cos(u_time * 31.0 + aPhase * 9.4248);
  // 星尘重聚：起点、弧线和终点都由同一个进度决定，反向拖动能原路返回。
  float p = u_progress;
  float seed = fract(aPhase * 37.13), k = fract(aPhase * 5.98);
  float pink = smoothstep(.01, .32, aHeart.z + .075 * (aPhase - .5));
  float center = 1. - smoothstep(.04, .65, length(aHeart.xy - vec2(0., .31)));
  float outP = smoothstep(.10 + .115 * seed, .44 + .09 * k, p);
  float inP = smoothstep(.38 + .11 * seed + .12 * pink, .78 + .12 * pink + .025 * k, p);
  float freeP = outP * (1. - inP);
  float angle = aPhase * 6.283185;
  float radiusSeed = fract(sin((float(gl_VertexID) + 5.) * 17.137) * 43758.5453);
  float turn = angle + 1.45 * p + .23 * sin(5. * p + angle);
  vec2 cloud = vec2(cos(turn), sin(turn)) * (.17 + 1.22 * sqrt(radiusSeed));
  cloud.y = cloud.y * .83 + .20;
  vec2 star = aStar * (1. - .17 * smoothstep(0., .16, p));
  vec2 pos = mix(mix(star, cloud, outP), aHeart.xy * .80, inP);
  pos += vec2(-sin(angle), cos(angle)) * .31 * sin(3.14159265 * inP) * (seed - .5);
  float depth = freeP * (radiusSeed - .5) * 1.5;

  float tint = smoothstep(.22 + .21 * seed, .62 + .12 * seed, p);
  float glint = smoothstep(.86, 1., seed) * pow(.5 + .5 * sin(u_time * 2.4 + aPhase * 61.), 8.);
  vec3 gold = mix(u_starBody, u_starCore, .72 * (1. - smoothstep(0., .55, length(aStar))));
  vec3 blush = mix(u_iceBlue * 1.46, u_blush * (1.26 + 1.55 * center), pink) * (1. + .8 * glint);
  float diameter = mix(.146, .124 + .048 * center, pink) * (.76 + .45 * seed + .48 * glint);
  float alpha = 1. + .75 * freeP * pow(.5 + .5 * cos(21. * p + angle), 4.);

  float age = u_flow.z;
  float iceShape = smoothstep(.76,1.,p);
  float goldShape = 1.-smoothstep(.0,.24,p);
  float rise=age-.26-.24*pos.y;
  float boost=(iceShape+goldShape)*.92*exp(-rise*rise*48.);
  float sparkleSize=1.+.26*boost;
  if(u_echo==1){
    float tail = float(gl_InstanceID);
    float lag=.19+.31*seed+.042*tail;
    vec2 dir;
    if(iceShape>.01){
      pos=.8*aHeart.xy;
      lag+=.18*pos.y;
      dir=normalize(pos-vec2(0.,.14)+.001);
      dir=normalize(dir+vec2(.39*sign(dir.x),.27)+vec2(sin(angle),cos(angle))*.22);
      blush=mix(u_iceBlue,u_blush,smoothstep(.35,.76,k))*1.65;
    }else{
      pos=aStar;
      float r=length(pos);
      float az=atan(pos.y+.00001,pos.x)+(k-.5)*1.25;
      dir=vec2(cos(az),sin(az));
      lag+=.15*r-.09;
      gold=mix(u_starBody,u_starCore,.26+.5*k);
    }
    float f=clamp((age-lag)/(1.08+.74*aPhase),0.,1.);
    float fly=f*(2.-f);
    float reach=mix(.90,1.,iceShape);
    pos+=dir*reach*fly*(.45+1.18*radiusSeed);
    pos.y+=reach*(.43*fly-.82*f*f);
    depth=(seed-.5)*fly*1.3*reach;
    alpha=(iceShape+goldShape)*smoothstep(0.,.09,f)*(1.-smoothstep(.24,1.,f))*exp(-tail*.98);
    sparkleSize=(.72+.85*seed)*(1.-.43*f)*(1.-.2*tail);
    boost=0.;
  }
  vec2 sp = pos * (1.02 * pop) + vec2(fx, fy) * vib * conv * mix(1., .45, tint);
  vec3 offset = u_camR * sp.x + u_camU * sp.y + cross(u_camR, u_camU) * depth * pop;
  vec4 clip = projectionMatrix * modelViewMatrix * vec4(c + offset, 1.);
  gl_Position = clip;
  float size = (u_echo==1 ? mix(.085,.135,tint) : mix(aSize,diameter,tint)*(1.+.10*freeP))*sparkleSize;
  gl_PointSize = clamp(size * u_pixelScale * pop / max(clip.w, .1), mix(1.5, 2., tint), 42.);
  v_color = mix(gold, blush, tint)*(1.+boost);
  v_life = alpha * starP * (.82 + .18 * sin(u_time * (1.3 + fract(aPhase * 7.)) + aPhase * 20.)) * conv;
}`;

  const STARPART_FS = `#version 300 es
precision highp float;
in vec3 v_color; in float v_life;
uniform float u_progress;
out vec4 fragColor;
void main(){
  if (v_life <= 0.001) discard;
  vec2 p = gl_PointCoord * 2.0 - 1.0;
  float rr = dot(p, p);
  if (rr > 1.0) discard;
  float glow = 0.95 * exp(-rr * 9.0) + 0.06 * exp(-rr * 2.6);
  glow = mix(glow, exp(-rr * 25.) + .095 * exp(-rr * 3.8), smoothstep(.1, .9, u_progress));
  fragColor = vec4(v_color * glow * v_life, 1.0);
}`;

  /* 树顶星爆发火花：与源项目 SparkBurst 同一套参数（90 颗、重力 -0.75、drag 2.1） */
  const BURST_VS = `#version 300 es
precision highp float;
uniform mat4 projectionMatrix, modelViewMatrix;
uniform float u_pixelScale;
in vec3 position; in vec3 aColor; in float aSize; in float aLife;
out vec3 v_color; out float v_life;
void main(){
  v_color = aColor; v_life = aLife;
  if (aLife <= 0.001) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); gl_PointSize = 0.0; return; }
  vec4 clip = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  gl_Position = clip;
  float sz = aSize * u_pixelScale / max(clip.w, 0.1);
  gl_PointSize = clamp(sz * (0.4 + 0.8 * sin(aLife * 3.14159)), 0.0, 42.0);
}`;

  const BURST_FS = `#version 300 es
precision highp float;
in vec3 v_color; in float v_life;
out vec4 fragColor;
void main(){
  if (v_life <= 0.001) discard;
  vec2 p = gl_PointCoord * 2.0 - 1.0;
  float rr = dot(p, p);
  if (rr > 1.0) discard;
  float rays = exp(-abs(p.x) * 20.0) * exp(-abs(p.y) * 2.5)
             + exp(-abs(p.y) * 20.0) * exp(-abs(p.x) * 2.5);
  float glow = 1.05 * exp(-rr * 18.0) + 0.24 * rays;
  fragColor = vec4(v_color * glow * pow(v_life, 0.75), 1.0);
}`;


  /* ===== 主题：粉金星河（参考项目的默认主题 pinkGold，数值原样照搬） ===== */
  const THEME = {
    id: 'pinkGold', name: '粉金星河',
    palette: [[2.35, 1.85, 0.96], [2.15, 1.18, 1.72], [3.15, 2.86, 3.00], [1.65, 0.78, 1.32], [3.65, 2.85, 1.65]],
    starBody: [3.55, 2.26, 0.75],
    starCore: [9.5, 8.6, 6.8],
    skyBase: [0.006, 0.004, 0.006],
    skyGlow: [0.015, 0.007, 0.005],
    floorHaze: [0.030, 0.015, 0.008],
    ribbonColor: [2.75, 2.18, 2.52],
    sparkColors: [[3.8, 2.8, 1.4], [3.6, 2.1, 2.9], [4.2, 3.9, 3.5]]   // 树顶星爆发火花（themes.js:29-33）
  };

  const ICE_BLUE = [1.35, 2.30, 2.85];
  const BLUSH = [2.85, 1.98, 2.23];
  const ICE_CORE = [6.8, 8.6, 9.5];
  const ICE_SPARKS = [ICE_BLUE, BLUSH, [3.15, 3.04, 3.06]];
  function iceColor(warm, cool, mix) {
    if (mix === 0) return warm;
    if (mix === 1) return cool;
    return warm.map((v,i) => v + (cool[i]-v)*mix);
  }
  // One clock drives the palette, particle positions and the glowing silhouette.
  const THEME_HOLD = 4.6, THEME_FADE = 4;
  const SWIPE_THRESHOLD = 12; // CSS 像素，忽略轻触时的手指抖动
  const SWIPE_SECONDS = 1.5;
  const PHOTO_TIMEOUT_MS = 12000;
  const HALF_CYCLE = THEME_HOLD + THEME_FADE;
  function iceBlend(seconds) {
    const phase = seconds % (2 * HALF_CYCLE);
    const t = smooth(((phase % HALF_CYCLE) - THEME_HOLD) / THEME_FADE);
    return phase < HALF_CYCLE ? 1 - t : t;
  }

  /* ===== 画质档（照搬参考项目 QUALITY_PRESETS，数值按我们的页面重新标定） ===== */
  const QUALITY = {
    /* scaleMobile 对齐源项目 QUALITY_PRESETS（0.12/0.20/0.35）：手机 medium 先前我拍脑袋写 0.16，
       接进页面后量到树框内密度只有参考帧的 83%，就是这一档欠的。
       maxDpr/maxDim 比源项目压得更狠（源项目整屏只有 3D，我们上面还叠一张 2D canvas）。 */
    low:    { scaleDesktop: 0.16, scaleMobile: 0.10, maxDpr: 1.0,  maxDim: 900,  sizeBoost: 1.24 },
    medium: { scaleDesktop: 0.30, scaleMobile: 0.20, maxDpr: 1.25, maxDim: 1100, sizeBoost: 1.14 },
    high:   { scaleDesktop: 0.56, scaleMobile: 0.35, maxDpr: 1.5,  maxDim: 1400, sizeBoost: 1.04 }
  };

  /* ===== 与参考项目一致的树几何常量 ===== */
  const TAU = Math.PI * 2;
  const HEIGHT = 9.5, BOTTOM = 0.88, TURNS = 4.85, BASE_R = 3.72;
  const FOV = 47;
  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));

  /* ===== v2.0 相机轨道常数（DESIGN.md §4.3，每个数都注了源项目出处）=====
     源项目里"移动圣诞树"= 相机绕树转，树本体从来没有 position；这里同样只动相机。
     拖动/捏合/滚轮的**输入**在 index.html（裸 pointer 事件），这里只收 delta 并做阻尼。 */
  const ORBIT = {
    yawPx: 0.0065,            // 每像素弧度（Experience.js:900）
    pitchPx: 0.0048,          // （:901）
    pitchMin: -0.08, pitchMax: 1.12,   // 到端点硬停，不橡皮筋（:901）
    distMin: 12, distMax: 36, // 夹取（:907 / :943 同一个区间）
    pinchK: 0.045,            // 双指：(lastDist - d) * 0.045（:907）
    wheelK: 0.013,            // 滚轮：deltaY * 0.013（:943）
    spin: 0.08,               // 松手自转 rad/s（:984）
    dampSoft: 3.2, dampFirm: 11.0,     // camDamp = 1-exp(-dt*k)，k 在开场生长期取软值（:989）
    /* [v2.1.1] 追赶上限。源项目只写 `yaw += (target-yaw)*camDamp`，没有任何封顶：
       甩一下 = target 瞬间跑到好几 rad 前面，相机就在接下来一两帧里把这笔"欠账"整个吐出来，
       连着甩几次欠账还会叠——用户看到的就是"越转越快"（沙箱实测峰值从 22°/s 一路涨到 43°/s）。
       封顶分两层：① 欠账超过 lagMax 就把 **target** 拉回来（动 target 不会跳画面）；
       ② 每帧最多走 rateMax，慢拖仍然 1:1 跟手，快甩只是"追得比较果断"。 */
    lagYaw: 0.50, rateYaw: 3.2,        // 扫描过 30/60/120fps：慢拖 300px 跟手 101%，连甩峰值锁在 183°/s
    lagPitch: 0.16, ratePitch: 2.4,     //（旧写法同一动作能冲到 1075°/s，那就是"越转越快"）
    lagDist: 2.6, rateDist: 12.0,       // 缩放同理，免得一次捏合把距离甩飞
    /* 树在竖直轴上的轮廓半径：与 helixPoint 的 r = BASE_R*(1-t)^0.90 必须一致，
       否则"点树"的取交点会落在树前面/后面。 */
    radiusAt(y) {
      const t = clamp((y - BOTTOM) / (HEIGHT - BOTTOM), 0, 1);
      return BASE_R * Math.pow(1 - t, 0.90);
    }
  };
  const smooth = (x) => { const t = clamp(x, 0, 1); return t * t * (3 - 2 * t); };

  class RNG {
    constructor(seed = 2026) { this.s = (seed | 0) || 1; }
    rand() {
      let x = this.s;
      x ^= x << 13; x ^= x >>> 17; x ^= x << 5;
      this.s = x;
      return (x >>> 0) / 4294967296;
    }
    between(a, b) { return a + (b - a) * this.rand(); }
    int(n) { return Math.floor(this.rand() * n); }
    normal(mean = 0, std = 1) {
      const u1 = Math.max(1e-12, this.rand()), u2 = this.rand();
      return mean + std * Math.sqrt(-2 * Math.log(u1)) * Math.cos(TAU * u2);
    }
    pick(arr, weights) {
      if (!weights) return arr[this.int(arr.length)];
      let r = this.rand();
      for (let i = 0; i < arr.length; i++) { r -= weights[i]; if (r <= 0) return arr[i]; }
      return arr[arr.length - 1];
    }
  }

  function helixPoint(t, shift = 0) {
    const rem = Math.max(0, 1 - t);
    const r = BASE_R * Math.pow(rem, 0.90);
    const angle = TAU * TURNS * t + 0.35 + shift;
    const y = BOTTOM + (HEIGHT - BOTTOM) * t;
    return [r, angle, y];
  }
  function ribbonWidth(t) {
    const rem = Math.max(0, 1 - t);
    const wave = 0.32 + 0.095 * Math.pow(Math.sin(t * TAU * 2.4 + 0.6), 2);
    return Math.min(wave * Math.sqrt(rem), (0.72 * (HEIGHT - BOTTOM) / 0.90) * rem);
  }

  const GRID_N = 1600;
  const ARC_LUT = (function () {
    const lut = new Float64Array(GRID_N + 1);
    const [r0, a0, y0] = helixPoint(0);
    let last = [r0 * Math.cos(a0), y0, r0 * Math.sin(a0)];
    let acc = 0;
    for (let i = 1; i <= GRID_N; i++) {
      const [r, a, y] = helixPoint(i / GRID_N);
      const cur = [r * Math.cos(a), y, r * Math.sin(a)];
      acc += Math.hypot(cur[0] - last[0], cur[1] - last[1], cur[2] - last[2]);
      lut[i] = acc;
      last = cur;
    }
    return lut;
  })();
  function sampleArcT(rng, begin = 0, end = 1) {
    let lo = Math.max(0, Math.floor(begin * GRID_N));
    let hi = Math.min(GRID_N, Math.ceil(end * GRID_N));
    const v = rng.between(ARC_LUT[lo], ARC_LUT[hi]);
    while (lo + 1 < hi) {
      const mid = (lo + hi) >> 1;
      if (ARC_LUT[mid] < v) lo = mid; else hi = mid;
    }
    const denom = Math.max(1e-9, ARC_LUT[hi] - ARC_LUT[lo]);
    return clamp((lo + (v - ARC_LUT[lo]) / denom) / GRID_N, begin, end);
  }

  /* ---------- 粒子生成（参考项目 TreeParticles.rebuild 的 1:1 移植） ---------- */
  function buildParticles(qualityScale) {
    const rng = new RNG(2026);
    const extra = new RNG(8202026);
    const pos = [], scat = [], col = [], size = [], phase = [], kind = [], speed = [];

    const n = (base) => Math.max(1, Math.round(base * qualityScale));

    const makeScatter = (tx, ty, tz, k, rGen) => {
      if (k === 4 || k === 5 || k === 12) return [tx, ty, tz];
      const angle = Math.atan2(tz, tx) + rGen.normal(0, 0.65) + ty * 0.22;
      const baseR = (k === 0 || k === 13 || k === 14) ? rGen.between(6.5, 19.5) : rGen.between(3.2, 13.8);
      const phi = rGen.between(-0.68, 0.78);
      const sy = 4.6 + Math.sin(phi) * baseR * 0.68 + rGen.normal(0, 0.45);
      const horiz = Math.cos(phi) * baseR;
      return [horiz * Math.cos(angle), sy, horiz * Math.sin(angle)];
    };
    const add = (x, y, z, role, gain, blend, sz, k, sp = 0, rGen = rng) => {
      pos.push(x, y, z);
      const [sx, sy, sz2] = makeScatter(x, y, z, k, rGen);
      scat.push(sx, sy, sz2);
      col.push(role, gain, blend);
      size.push(sz);
      phase.push(rGen.between(0, TAU));
      kind.push(k);
      speed.push(sp);
    };

    const rings = [2, 2.7, 3.5, 4.4, 5.4, 6.5, 7.7, 9, 10.4, 11.9, 13.5, 15.3];
    const ringWeight = rings.map((r) => Math.pow(r, 0.8));
    const ringSum = ringWeight.reduce((a, b) => a + b, 0);
    const pickRing = () => {
      let r = rng.rand() * ringSum;
      for (let i = 0; i < rings.length; i++) { r -= ringWeight[i]; if (r <= 0) return i; }
      return rings.length - 1;
    };

    /* 1. 银河底座 12 道波纹同心环 */
    for (let i = 0; i < n(65000); i++) {
      const base = rings[pickRing()];
      const a = rng.between(0, TAU);
      let r = base + 0.075 * Math.sin(3 * a + base * 0.8) + 0.04 * Math.sin(7 * a - base) + rng.normal(0, 0.10 + base * 0.016);
      const edge = smooth((r - 10.5) / 6.5);
      r += 0.10 * Math.pow(Math.max(0, r - 10), 2);
      const role = rng.pick([0, 1, 2], [0.46, 0.34, 0.20]);
      const gain = rng.between(0.45, 0.95) * (1 - edge);
      add(r * Math.cos(a), rng.normal(0.02, 0.04), r * Math.sin(a), role, gain, 0.25, rng.between(0.045, 0.095), 0);
    }
    /* 2. 底座星云盘面与四条螺旋臂 */
    for (let i = 0; i < n(48000); i++) {
      let r = Math.sqrt(rng.between(4, 16.6 * 16.6));
      const a = rng.between(0, TAU);
      const edge = smooth((r - 10.5) / 6.5);
      r += 0.10 * Math.pow(Math.max(0, r - 10), 2);
      const role = rng.pick([0, 1, 3], [0.44, 0.32, 0.24]);
      const gain = rng.between(0.25, 0.72) * (1 - edge);
      add(r * Math.cos(a), rng.normal(0.01, 0.05), r * Math.sin(a), role, gain, 0.18, rng.between(0.044, 0.096), 0);
    }
    for (let i = 0; i < n(24000); i++) {
      const arm = rng.int(4);
      let r = rng.between(2.5, 16);
      const a = (arm * Math.PI) / 2 + r * 0.33 + rng.normal(0, 0.10);
      const f = rng.between(0.28, 0.80) * (1 - smooth((r - 10.5) / 6.5));
      r += 0.10 * Math.pow(Math.max(0, r - 10), 2);
      const role = arm === 1 ? 1 : 0;
      add(r * Math.cos(a), rng.normal(0.04, 0.035), r * Math.sin(a), role, f, 0.2, rng.between(0.05, 0.102), 0);
    }
    /* 3. 底座星芒闪烁 + 中心光核 */
    for (let i = 0; i < n(4200); i++) {
      let r = Math.sqrt(rng.between(2.5 * 2.5, 16 * 16));
      const a = rng.between(0, TAU);
      const fade = 1 - smooth((r - 10.5) / 6.5);
      r += 0.10 * Math.pow(Math.max(0, r - 10), 2);
      const role = rng.pick([4, 0, 1], [0.45, 0.29, 0.26]);
      add(r * Math.cos(a), rng.between(0.03, 0.12), r * Math.sin(a), role, 1.15 * fade, 0.2, rng.between(0.094, 0.21), 7);
    }
    for (let i = 0; i < n(800); i++) {
      const r = Math.abs(rng.normal(0.20, 0.11));
      const a = rng.between(0, TAU);
      add(r * Math.cos(a), rng.normal(0.4, 0.18), r * Math.sin(a), 0, rng.between(0.9, 1.25), 0.1, rng.between(0.055, 0.11), 7);
    }
    add(0, 0.35, 0, 0, 0.55, 0.0, 1.45, 6);
    add(0, 0.39, 0, 0, 1.05, 0.2, 0.52, 6);
    /* 4. 圣诞树主螺旋丝带粒子 (kind 1) */
    for (let i = 0; i < n(50000); i++) {
      const t = sampleArcT(rng);
      const [r0, a0, y0] = helixPoint(t);
      const w = ribbonWidth(t);
      const across = rng.between(-1, 1);
      const meridian = across * w;
      const slope = (-0.9 * BASE_R) / (HEIGHT - BOTTOM) * Math.pow(Math.max(0.001, 1 - t), -0.1);
      const r = r0 + meridian * (-0.38) + rng.normal(0, 0.032 * Math.sqrt(1 - t) + 0.002);
      const a = a0 + rng.normal(0, 0.024);
      const y = y0 + meridian * (1.0 - slope * 0.04) + rng.normal(0, 0.025 * Math.sqrt(1 - t) + 0.002);
      const role = rng.pick([1, 0, 2], [0.56, 0.28, 0.16]);
      const gain = rng.between(0.48, 0.96) * (0.45 + 0.55 * smooth(t / 0.14));
      add(r * Math.cos(a), y, r * Math.sin(a), role, gain, 0.25, rng.between(0.045, 0.095), 1);
    }
    /* 5. 螺旋亮边细丝 (kind 2) */
    for (let i = 0; i < n(18000); i++) {
      const t = sampleArcT(rng);
      const [r0, a0, y0] = helixPoint(t);
      const w = ribbonWidth(t);
      const across = [-0.75, -0.28, 0.33, 0.78][rng.int(4)] + rng.normal(0, 0.11);
      const r = r0 - across * w * 0.38 + rng.normal(0, 0.022 * Math.sqrt(1 - t) + 0.001);
      const y = y0 + across * w + rng.normal(0, 0.017 * Math.sqrt(1 - t) + 0.001);
      const gain = rng.between(0.85, 1.15) * (0.40 + 0.60 * smooth(t / 0.12));
      add(r * Math.cos(a0), y, r * Math.sin(a0), 2, gain, 0.3, rng.between(0.048, 0.092), 2);
    }
    /* 6. 垂落流苏粒子 (kind 8) */
    for (let i = 0; i < n(20000); i++) {
      const t = sampleArcT(rng, 0, 0.94);
      const [r0, a0, y0] = helixPoint(t);
      const along = Math.pow(rng.rand(), 0.6);
      const drop = (0.28 + 0.42 * (1 - t)) * along;
      const r = r0 + drop * 0.20 + rng.normal(0, 0.12 * Math.sqrt(1 - t));
      const a = a0 + rng.normal(0, 0.023);
      const y = y0 - drop + rng.normal(0, 0.10 * Math.sqrt(1 - t));
      const role = rng.pick([1, 3, 0], [0.45, 0.40, 0.15]);
      add(r * Math.cos(a), y, r * Math.sin(a), role, rng.between(0.35, 0.85), 0.15, rng.between(0.042, 0.095), 8);
    }
    /* 7. 树冠顶部对称副螺旋亮纹 */
    for (let i = 0; i < n(2000); i++) {
      const t = sampleArcT(rng, 0.81, 1);
      const [r0, a0, y0] = helixPoint(t, Math.PI);
      const w = ribbonWidth(t);
      const y = y0 + rng.between(-0.5, 0.5) * w;
      const r = r0 + rng.normal(0, 0.014 * Math.sqrt(1 - t));
      const gain = 0.85 * smooth((t - 0.81) / 0.075);
      add(r * Math.cos(a0), y, r * Math.sin(a0), 0, gain, 0.25, rng.between(0.048, 0.087), 2);
    }
    /* 8. 树内体积填充 (kind 3) */
    for (let i = 0; i < n(25000); i++) {
      const t = Math.pow(rng.rand(), 1.25) * 0.96;
      const [mr, , y] = helixPoint(t);
      const a = rng.between(0, TAU);
      const r = mr * Math.sqrt(rng.between(0.035, 1));
      const role = rng.pick([1, 3, 0], [0.46, 0.38, 0.16]);
      add(r * Math.cos(a), y, r * Math.sin(a), role, rng.between(0.32, 0.82), 0.15, rng.between(0.04, 0.096), 3);
    }
    /* 9. 树体珠光装饰球 (kind 11) */
    for (let i = 0; i < n(650); i++) {
      const t = Math.pow(rng.rand(), 1.45) * 0.93;
      const [mr, , y] = helixPoint(t);
      const a = rng.between(0, TAU);
      const r = mr * Math.sqrt(rng.between(0.04, 0.96));
      const role = rng.pick([2, 4, 1, 0], [0.33, 0.31, 0.28, 0.08]);
      const sz = rng.rand() < 0.055 ? rng.between(0.34, 0.44) : rng.between(0.16, 0.33);
      add(r * Math.cos(a), y, r * Math.sin(a), role, 1.15, 0.2, sz, 11, rng.between(0.15, 0.8));
    }
    /* 10. 树身与底座十字闪烁星芒 (kind 10) */
    for (let i = 0; i < n(160); i++) {
      const t = Math.pow(rng.rand(), 1.25) * 0.92;
      const [mr, , y] = helixPoint(t);
      const r = mr * rng.between(0.45, 1.03);
      const a = rng.between(0, TAU);
      const role = rng.pick([2, 4, 0]);
      add(r * Math.cos(a), y, r * Math.sin(a), role, 1.35, 0.25, rng.between(0.33, 0.60), 10, rng.between(0.2, 1.3));
    }
    for (let i = 0; i < n(140); i++) {
      const r = rng.between(3.5, 15);
      const a = rng.between(0, TAU);
      const role = rng.pick([4, 0, 1], [0.45, 0.30, 0.25]);
      add(r * Math.cos(a), rng.between(0.05, 0.18), r * Math.sin(a), role, 1.2, 0.2, rng.between(0.24, 0.48), 10, rng.between(0.2, 1.2));
    }
    /* 11. 遥远背景星辰 (kind 4) */
    for (let i = 0; i < n(14000); i++) {
      const role = rng.pick([0, 2, 1], [0.43, 0.32, 0.25]);
      add(rng.between(-45, 45), rng.between(-7, 33), rng.between(-45, 45), role, rng.between(0.45, 1.15), 0.15, rng.between(0.09, 0.216), 4);
    }
    /* 12. 飘落雪花 (kind 5) 与前景柔焦光斑 (kind 12) */
    for (let i = 0; i < n(3200); i++) {
      const role = rng.pick([0, 2, 1], [0.42, 0.32, 0.26]);
      add(rng.between(-18, 18), rng.between(-4, 27), rng.between(-18, 18), role, rng.between(0.68, 1.25), 0.2, rng.between(0.1125, 0.275), 5, rng.between(0.45, 1.15));
    }
    for (let i = 0; i < n(65); i++) {
      const role = rng.pick([0, 2, 1], [0.42, 0.32, 0.26]);
      add(rng.between(-16, 16), rng.between(-3, 20), rng.between(-10, 12), role, 0.26, 0.15, rng.between(0.5, 1.12), 12, rng.between(0.35, 0.85));
    }
    /* 13. 底座外圈补充星尘 (kind 13 / 14) */
    for (let i = 0; i < n(10000); i++) {
      let r = Math.sqrt(extra.between(3.8 * 3.8, 16.5 * 16.5));
      const a = extra.between(0, TAU);
      const gain = extra.between(0.65, 1.15) * (1 - smooth((r - 10.5) / 6.5));
      r += 0.10 * Math.pow(Math.max(0, r - 10), 2);
      const role = extra.pick([4, 2, 1], [0.44, 0.30, 0.26]);
      add(r * Math.cos(a), extra.between(0.025, 0.10), r * Math.sin(a), role, gain, 0.2, extra.between(0.105, 0.22), 13, 0, extra);
    }
    for (let i = 0; i < n(4800); i++) {
      const r = Math.sqrt(extra.between(7 * 7, 22 * 22));
      const a = extra.between(0, TAU);
      const y = -Math.log(Math.max(1e-7, extra.rand())) + 0.08;
      const fade = (1 - smooth((r - 10) / 13)) * Math.exp(-y * 0.13);
      const role = extra.pick([0, 2, 1], [0.45, 0.30, 0.25]);
      add(r * Math.cos(a), y, r * Math.sin(a), role, fade * extra.between(0.38, 0.82), 0.15, extra.between(0.085, 0.205), 14, extra.between(0.2, 0.65), extra);
    }

    return {
      count: pos.length / 3,
      densityNormalizer: clamp(Math.pow(0.75 / qualityScale, 0.55), 0.75, 2.15),
      /* [v2.1] 文字通路：aTextPos 是"这颗粒子要飞去笔画上的哪一点"（文字局部平面坐标），
         aTextSel 是开关。默认全 0 = 完全没参与，散开时只当星云。
         缓冲大小与粒子数同阶（约 25 万 → 3MB + 1MB），只分配一次，之后靠 bufferSubData 改内容。 */
      text: new Float32Array(pos.length), sel: new Float32Array(pos.length / 3),
      pos: new Float32Array(pos), scat: new Float32Array(scat), col: new Float32Array(col),
      size: new Float32Array(size), phase: new Float32Array(phase),
      kind: new Float32Array(kind), speed: new Float32Array(speed)
    };
  }

  /* ---------- 丝绸绸带网格（参考项目 RibbonMesh 的 1:1 移植） ---------- */
  function buildRibbon() {
    const samples = 900;
    const positions = [], edges = [], progresses = [], indices = [];
    for (let track = 0; track < 2; track++) {
      const offset = positions.length / 3;
      const shift = track * Math.PI;
      for (let i = 0; i < samples; i++) {
        const t = i / (samples - 1);
        const [r0, a0, y0] = helixPoint(t, shift);
        const w = ribbonWidth(t) * (track === 0 ? 1.05 : 0.72);
        const cosA = Math.cos(a0), sinA = Math.sin(a0);
        for (const side of [-1, 1]) {
          const r = r0 - side * w * 0.36;
          const y = y0 + side * w;
          positions.push(r * cosA, y, r * sinA);
          edges.push(side);
          progresses.push(t);
        }
      }
      for (let i = 0; i < samples - 1; i++) {
        const b = offset + i * 2;
        indices.push(b, b + 1, b + 2, b + 1, b + 3, b + 2);
      }
    }
    return {
      position: new Float32Array(positions), edge: new Float32Array(edges),
      progress: new Float32Array(progresses), index: new Uint16Array(indices)
    };
  }

  /* ---------- [v2.7] 树顶星点云：62% 沿五角星轮廓、38% 内部（核心更密更大） ---------- */
  function buildStarParticles(count) {
    const rng = new RNG(20261207);
    const inStar = (x, y) => {
      let inside = false;
      for (let i = 0, j = STAR_SHAPE.length - 1; i < STAR_SHAPE.length; j = i++) {
        const a = STAR_SHAPE[i], b = STAR_SHAPE[j];
        if ((a[1] > y) !== (b[1] > y) &&
            x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]) inside = !inside;
      }
      return inside;
    };
    const segs = STAR_SHAPE.map((a, i) => {
      const b = STAR_SHAPE[(i + 1) % STAR_SHAPE.length];
      return [a, b, Math.hypot(b[0] - a[0], b[1] - a[1])];
    });
    const total = segs.reduce((s, e) => s + e[2], 0);
    const star = new Float32Array(count * 2), phase = new Float32Array(count), size = new Float32Array(count);
    const heart = new Float32Array(count * 3);
    const outlineN = Math.round(count * 0.62);
    for (let i = 0; i < count; i++) {
      let x = 0, y = 0, s;
      if (i < outlineN) {
        let r = rng.rand() * total, k = 0;
        while (k < segs.length - 1 && r > segs[k][2]) { r -= segs[k][2]; k++; }
        const [a, b, L] = segs[k], f = L ? r / L : 0;
        x = a[0] + (b[0] - a[0]) * f; y = a[1] + (b[1] - a[1]) * f;
        const nx = (b[1] - a[1]) / (L || 1), ny = -(b[0] - a[0]) / (L || 1);
        const j = rng.normal(0, 0.016);
        x += nx * j; y += ny * j;
        s = rng.between(0.055, 0.105);
      } else {
        for (let tries = 0; tries < 24; tries++) {
          const a = rng.rand() * TAU, rr = Math.pow(rng.rand(), 0.55);
          const px = Math.cos(a) * rr, py = Math.sin(a) * rr * 1.05 - 0.06;
          if (inStar(px, py)) { x = px; y = py; break; }
        }
        s = (x * x + y * y < 0.10) ? rng.between(0.09, 0.16) : rng.between(0.045, 0.09);
      }
      star[i * 2] = x; star[i * 2 + 1] = y;
      phase[i] = rng.rand();
      size[i] = s;
    }
    const heartRim = Math.round(count * .30);
    // Sample by arc length to avoid bunching at the notch and pointed tip.
    const curve = [], steps = 256;
    let length = 0;
    for (let i = 0; i <= steps; i++) {
      const t = TAU*i/steps, c = Math.cos(t);
      const x = Math.sin(t)**3;
      const y = .32 + .06*(4 + 19*c - 2*c*c - 8*c**3 - 8*c**4);
      if (i) length += Math.hypot(x-curve[i-1].x, y-curve[i-1].y);
      curve.push({ x, y, length });
    }
    for (let i = 0, k = 1; i < heartRim; i++) {
      const d = length*i/heartRim;
      while (curve[k].length < d) k++;
      const a = curve[k-1], b = curve[k], u = (d-a.length)/(b.length-a.length);
      heart[3*i] = a.x + (b.x-a.x)*u + rng.normal(0,.029);
      heart[3*i+1] = a.y + (b.y-a.y)*u + rng.normal(0,.029);
    }
    for (let i = heartRim; i < count; i++) {
      // Pick the least crowded of a few random interior points once at startup.
      let best = -1;
      for (let trial = 0; trial < 5; trial++) {
        const x = rng.between(-.99,.99);
        const c = Math.sqrt(1 - Math.abs(x)**(2/3));
        const mid = .32 + .06*(4 - 2*c*c - 8*c**4), h = .06*c*(19 - 8*c*c);
        const px = x, py = mid + rng.between(-h,h);
        let nearest = Infinity;
        for (let j = 0; j < i; j++) {
          const dx = px - heart[3*j], dy = py - heart[3*j+1];
          nearest = Math.min(nearest, dx*dx + dy*dy);
          if (nearest <= best) break;
        }
        if (nearest > best) {
          best = nearest;
          heart[3*i] = px;
          heart[3*i+1] = py;
        }
      }
    }
    // Store distance to the actual contour once, including the cleft and tip.
    for (let i = 0; i < count; i++) {
      let d2 = Infinity;
      for (const p of curve) {
        const dx = heart[3*i] - p.x, dy = heart[3*i+1] - p.y;
        d2 = Math.min(d2, dx*dx + dy*dy);
      }
      heart[3*i+2] = Math.sqrt(d2);
    }
    return { star, heart, phase, size, count };
  }

  /* ---------- 轻柔细雪 ---------- */
  function buildBigSnow() {
    const rng = new RNG(992026);
    const N = 236;
    const position = new Float32Array(N * 3), size = new Float32Array(N),
      phase = new Float32Array(N), speed = new Float32Array(N), spin = new Float32Array(N);
    for (let i = 0; i < N; i++) {
      position[i * 3] = rng.between(-13.5, 13.5);
      position[i * 3 + 1] = rng.between(-2.0, 21.5);
      position[i * 3 + 2] = rng.between(-7.0, 10.5);
      size[i] = rng.between(.19,.59);
      phase[i] = rng.between(0, TAU);
      speed[i] = rng.between(.77,1.64);
      spin[i] = (rng.rand() < 0.5 ? -1 : 1) * rng.between(0.16, 0.40);
    }
    return { position, size, phase, speed, spin };
  }

  /* ============================ 小工具：矩阵 ============================ */
  function perspective(out, fovyRad, aspect, near, far) {
    const f = 1 / Math.tan(fovyRad / 2), nf = 1 / (near - far);
    out[0] = f / aspect; out[1] = 0; out[2] = 0; out[3] = 0;
    out[4] = 0; out[5] = f; out[6] = 0; out[7] = 0;
    out[8] = 0; out[9] = 0; out[10] = (far + near) * nf; out[11] = -1;
    out[12] = 0; out[13] = 0; out[14] = 2 * far * near * nf; out[15] = 0;
    return out;
  }
  /* 直接算 view 矩阵（模型矩阵是单位阵，所以 modelViewMatrix === view） */
  function lookAt(out, ex, ey, ez, cx, cy, cz) {
    let zx = ex - cx, zy = ey - cy, zz = ez - cz;
    let l = 1 / Math.hypot(zx, zy, zz); zx *= l; zy *= l; zz *= l;
    /* x = normalize(cross(up, z))，up=(0,1,0) → cross(up,z) = (zz, 0, -zx) */
    let xx = zz, xy = 0, xz = -zx;
    l = 1 / (Math.hypot(xx, xy, xz) || 1); xx *= l; xy *= l; xz *= l;
    const yx = zy * xz - zz * xy, yy = zz * xx - zx * xz, yz = zx * xy - zy * xx;
    out[0] = xx; out[1] = yx; out[2] = zx; out[3] = 0;
    out[4] = xy; out[5] = yy; out[6] = zy; out[7] = 0;
    out[8] = xz; out[9] = yz; out[10] = zz; out[11] = 0;
    out[12] = -(xx * ex + xy * ey + xz * ez);
    out[13] = -(yx * ex + yy * ey + yz * ez);
    out[14] = -(zx * ex + zy * ey + zz * ez);
    out[15] = 1;
    return out;
  }

  /* ===== [v2.1] 星云中的照片：手写的一小块 billboard 通路 =====
     源项目的照片墙是 three.js 的 textured Mesh，我们零依赖，所以自己画四边形。
     世界坐标 = center + camRight·(x·w/2) + camUp·(y·h/2) → 永远正对相机：
     照片的**位置**是世界系固定的（拖树有真视差、会跟着星云一起绕），
     但**画面**永远正面朝向你（否则转到侧面就成一条边，照片就白放了）。 */
  const PHOTO_VS = [
    '#version 300 es',
    'precision highp float;',
    'in vec2 aCorner;',
    'uniform mat4 projectionMatrix;',
    'uniform mat4 modelViewMatrix;',
    'uniform vec3 u_center;',
    'uniform vec3 u_camRight;',
    'uniform vec3 u_camUp;',
    'uniform vec2 u_size;',
    'out vec2 v_uv;',
    'void main() {',
    '  v_uv = aCorner * 0.5 + 0.5;',
    '  vec3 wp = u_center + u_camRight * (aCorner.x * u_size.x * 0.5) + u_camUp * (aCorner.y * u_size.y * 0.5);',
    '  gl_Position = projectionMatrix * modelViewMatrix * vec4(wp, 1.0);',
    '}'
  ].join('\n');

  const PHOTO_FS = [
    '#version 300 es',
    'precision highp float;',
    'in vec2 v_uv;',
    'uniform sampler2D u_tex;',
    'uniform vec4 u_uv;        // (scaleX, scaleY, offX, offY)：等比 cover 裁切',
    'uniform vec2 u_round;     // 圆角半径，uv 单位、两轴各给一个（不然长宽比会把它拉歪）',
    'uniform float u_alpha;',
    'uniform float u_exposure;',
    'uniform float u_focus;',
    'out vec4 fragColor;',
    'void main() {',
    '  vec2 uv = v_uv * u_uv.xy + u_uv.zw;',
    '  vec2 hs = vec2(0.5) - u_round;',
    '  float d = length(max(abs(v_uv - 0.5) - hs, 0.0)) - min(u_round.x, u_round.y);',
    '  float a = 1.0 - smoothstep(0.0, 0.012, d);',
    '  if (a <= 0.004) discard;',
    '  vec4 photo = texture(u_tex, uv);',
    '  vec3 c = photo.rgb * u_exposure;',
    '  /* 边缘一圈极细暖金：照片要像星河里的一片亮片，不是贴上去的白方块（§6.0）*/',
    '  float ring = 1.0 - smoothstep(0.0, 0.009, abs(d + 0.002));',
    '  c += vec3(1.0, 0.86, 0.62) * ring * 0.22 * (1.0 - u_focus);',
    '  /* 透明 PNG 在星海里也按图片自身的 alpha 混合，透明区不再被画成黑底；放大那张不画暖金描边 */',
    '  fragColor = vec4(c, a * u_alpha * photo.a);',
    '}'
  ].join('\n');

  /* ============================ 渲染器 ============================ */
  /* 属性名 ↔ buildParticles 里的字段 ↔ 分量数，一张表说清
     （曾经因为键名不一致，aColorSpec 绑了 undefined → 画出一屏黑） */
  const ATTRS = [['position', 'pos', 3], ['aScatterPos', 'scat', 3], ['aColorSpec', 'col', 3],
    ['aSize', 'size', 1], ['aPhase', 'phase', 1], ['aKind', 'kind', 1], ['aSpeed', 'speed', 1],
    ['aTextPos', 'text', 3], ['aTextSel', 'sel', 1]];   // [v2.1] 文字

  class GalaxyTree {
    constructor(canvas, opts = {}) {
      this.canvas = canvas;
      this.quality = opts.quality || 'medium';
      this.renderScale = 1;
      this.slowWindows = this.fastWindows = 0;
      this.mobile = !!opts.mobile;
      /* [v2.7] 默认视角对齐参考项目（Experience.js:134-140）：开场从
         yaw=-π*0.85 / pitch=0.20 / distance=基准×1.22 一路滑到 yaw=-π/2 / pitch=0.36 / distance=基准；
         宽屏再由 viewDistance() 按源项目 :747-751 再拉近 12%（树散成星云时还原）。
         竖屏手机的基准是 22、其余 23（源项目 :180-182），见 _defaultDistance()。 */
      const baseDist = opts.distance || 23.0;
      this.distance = baseDist * 1.22;
      this.targetY = opts.targetY != null ? opts.targetY : (this.mobile ? 5.15 : 4.25);
      this.pitch = 0.20;
      this.yaw = -Math.PI * 0.85;
      /* 轨道的"意图"存 target*，实际值每帧按 camDamp 追上去（源项目 :989-992） */
      this.targetYaw = -Math.PI / 2;
      this.targetPitch = 0.36;
      this.targetDistance = baseDist;
      this.dragging = 0;                    // 活跃指针数；>0 时暂停自转（:984）
      if (opts.orbit && opts.orbit.distance) {
        ORBIT.distMin = opts.orbit.distance.min; ORBIT.distMax = opts.orbit.distance.max;
      }
      this.autoSpin = opts.autoSpin === false ? 0
        : (typeof opts.autoSpin === 'number' ? opts.autoSpin : ORBIT.spin);
      this.intro = 0;
      this._resetTheme();
      /* [开场] 相机专用偏航：只加在取景上，不进 yaw/targetYaw。
         开场转完归零，树的终态机位（§6.2 定标）与拖拽/自转那套阻尼都不受影响。 */
      this.introYaw = 0;
      /* 亮度标定旋钮：源码里这三个数是写死的，我们按参考片的实测亮度重标定（见 DESIGN.md §6.2） */
      this.exposure = opts.exposure != null ? opts.exposure : 1.05;
      this.bloomStrength = opts.bloom != null ? opts.bloom : 0.62;
      this.gain = opts.gain != null ? opts.gain : 1.8;
      this.floorGain = opts.floorGain != null ? opts.floorGain : 0.72;
      /* [v2.1] 星云 + 文字：scatter 0→1 = 树散成星云；textAmount 0→1 = 星云里浮出字 */
      this.scatter = 0;
      this.textAmount = 0;
      this.textCenter = opts.textCenter || [0, 5.45, 0];
      /* [v2.4] 横屏分栏：文字与放大照片各自沿"相机右轴"平移，单位是半屏宽的比例
         （-1 = 移到左边缘外，0 = 正中，+1 = 右边缘外）。竖屏一律 0，行为与 v2.3 完全一致。 */
      this.textTwist = 0;
      this.textWord = 0;                    // [v2.20] #sky 矢量字面层接管量（粒子字随它退场）
      this.textPan = 0; this.photoPan = 0; this.photoPanY = 0; this.dolly = 0; this.textScale = 1;   // [v2.4] dolly：整个机位左右横移（分栏用）
      this.focusBox = [0.92, 0.70];   // 放大照片占屏比例 [宽, 高]；横屏分栏时页面会改成 [0.44, 0.84]
      this.textInfo = { lines: 0, points: 0, picked: 0 };
      /* [v2.1] 照片层：gate 跟着星云开合；focus = 正在放大那张的序号（-1 = 没有） */
      this.photos = [];
      this.photoGate = 0; this.photoGateWant = 0;
      this.focus = -1; this.focusMix = 0;
      this.basis = null; this.cssW = 0; this.cssH = 0;
      this.photoW = opts.photoWidth || 2.60;        // [v2.3] 卡片整体加大（用户：图片太小了）
      /* [v2.2] 照片可以有很多张（真实相册动辄几十上百），但**显存不能按张数线性涨**：
         一张 1188×540 的 RGBA 是 2.6MB，74 张常驻 = 190MB + mipmap → 手机上迟早 context lost。
         所以照片改成"按需流送"：只有当前屏幕内的（加上正在放大的那一张）才下载 + 上传纹理，
         离开屏幕 75 帧以上就释放。一屏本来就只看得见十来张，效果一样，内存封顶。 */
      this.photoMax = opts.photoMax || 96;
      /* 通过缩小纹理的长边控制显存，保留足够的槽位，避免自转时反复驱逐。 */
      this.photoEdge = this.mobile ? 384 : 480;
      this.focusReady = false;
      this.photoBudget = opts.photoBudget || 60;
      this.photoUp = 3; this.photoDown = 4;
      this.nextPhotoCheck = 0;
      this.photoAspect = 0.75;            // 竖版照片；cover 裁切后框形不变
      this.treeVisible = true;
      this.floorVisible = true;
      this.starBurstDone = false;      // [v2.7] 星出现瞬间的火花/脉冲，只放一次
      this.starShakeStart = null;      // [v2.7] 星完全展示的时刻（振动从这里开始衰减）
      this._prevIntro = null;
      this.elapsed = 0;
      this.fps = 60;
      this._fpsAcc = 0; this._fpsFrames = 0;
      this.gl = null;
      this._prog = {};
      this.errors = [];
      this.debug = !!opts.debug;      // 打开后每步查一次 gl.getError()，真机排查用
      this.trace = [];
      this._initGL();
    }

    /* ---------- 着色器编译 ---------- */
    _shader(type, src) {
      const gl = this.gl, s = gl.createShader(type);
      gl.shaderSource(s, src); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
        const log = gl.getShaderInfoLog(s) || '';
        this.errors.push(log);
        if (global.console) console.error('[tree-gl] shader:', log.slice(0, 400));
      }
      return s;
    }
    _program(name, vsSrc, fsSrc) {
      const gl = this.gl;
      const p = gl.createProgram();
      gl.attachShader(p, this._shader(gl.VERTEX_SHADER, vsSrc));
      gl.attachShader(p, this._shader(gl.FRAGMENT_SHADER, fsSrc));
      gl.linkProgram(p);
      if (!gl.getProgramParameter(p, gl.LINK_STATUS)) {
        this.errors.push(gl.getProgramInfoLog(p) || 'link fail');
        return null;
      }
      const U = {}, A = {};
      const nu = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS);
      for (let i = 0; i < nu; i++) {
        const info = gl.getActiveUniform(p, i);
        /* 数组 uniform（u_palette[5]）在枚举里只出现一次、名字带 [0]：每个元素的位置都要登记。
           之前只留 [0] 和裸名，v3('u_palette[1]') 查不到就静默跳过——玫红/深玫/珍珠白
           四档色永远停在 (0,0,0)，整棵树只剩 0 号金色，渲出来一片金黄（对不上参考的粉金星河）。 */
        U[info.name] = gl.getUniformLocation(p, info.name);
        const mArr = /^(.*)\[0\]$/.exec(info.name);
        if (mArr) {
          const base = mArr[1];
          if (!(base in U)) U[base] = U[info.name];
          for (let k = 1; k < (info.size || 1); k++) {
            const nm = base + '[' + k + ']';
            U[nm] = gl.getUniformLocation(p, nm);
          }
        }
      }
      const na = gl.getProgramParameter(p, gl.ACTIVE_ATTRIBUTES);
      for (let i = 0; i < na; i++) { const info = gl.getActiveAttrib(p, i); A[info.name] = gl.getAttribLocation(p, info.name); }
      const o = { p, U, A };
      o.u = (n, v) => { const l = U[n]; if (l) gl.uniform1f(l, v); };
      o.i = (n, v) => { const l = U[n]; if (l) gl.uniform1i(l, v); };
      o.v3 = (n, v) => { const l = U[n]; if (l) gl.uniform3f(l, v[0], v[1], v[2]); };
      o.m4 = (n, v) => { const l = U[n]; if (l) gl.uniformMatrix4fv(l, false, v); };
      o.v2 = (n, a, b) => { const l = U[n]; if (l) gl.uniform2f(l, a, b); };
      o.v4 = (n, v) => { const l = U[n]; if (l) gl.uniform4f(l, v[0], v[1], v[2], v[3]); };
      this._prog[name] = o;
      return o;
    }
    _buf(data) { const gl = this.gl, b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW); return b; }

    /* ---------- [v2.7] 树顶星爆发火花池（源项目 SparkBurst 同参数：池 600/每次 90 颗） ---------- */
    _initBurst() {
      const gl = this.gl, N = this.burstMax = 240;
      this.bPos = new Float32Array(N * 3);
      this.bVel = new Float32Array(N * 3);
      this.bCol = new Float32Array(N * 3);
      this.bSize = new Float32Array(N);
      this.bAge = new Float32Array(N);
      this.bMaxAge = new Float32Array(N);
      this.bLife = new Float32Array(N);
      this._burstCursor = 0;
      this.burstAlive = false;
      this._burstDirty = false;
      this.burstBuf = { position: gl.createBuffer(), aColor: gl.createBuffer(), aSize: gl.createBuffer(), aLife: gl.createBuffer() };
      const dyn = (buf, data) => { gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferData(gl.ARRAY_BUFFER, data, gl.DYNAMIC_DRAW); };
      dyn(this.burstBuf.position, this.bPos);
      dyn(this.burstBuf.aColor, this.bCol);
      dyn(this.burstBuf.aSize, this.bSize);
      dyn(this.burstBuf.aLife, this.bLife);
    }
    /* 星出现的同一刻：90 颗火花 + 从树冠滚下去的脉冲波（源项目 Experience.js:969-973） */
    crownBurst() {
      if (!this.gl) return;
      const n = 90, O = [0, 9.93, 0];
      const colors = THEME.sparkColors.map((warm, i) => iceColor(warm, ICE_SPARKS[i], this.themeMix));
      for (let i = 0; i < n; i++) {
        const idx = this._burstCursor; this._burstCursor = (this._burstCursor + 1) % this.burstMax;
        const i3 = idx * 3;
        this.bPos[i3] = O[0] + (Math.random() - 0.5) * 0.25;
        this.bPos[i3 + 1] = O[1] + (Math.random() - 0.5) * 0.25;
        this.bPos[i3 + 2] = O[2] + (Math.random() - 0.5) * 0.25;
        const theta = Math.random() * TAU, phi = Math.acos(2 * Math.random() - 1);
        const speed = 1.6 + Math.random() * 4.2;
        this.bVel[i3] = Math.sin(phi) * Math.cos(theta) * speed;
        this.bVel[i3 + 1] = Math.cos(phi) * speed * 0.85 + 0.85;
        this.bVel[i3 + 2] = Math.sin(phi) * Math.sin(theta) * speed;
        const c = colors[i % colors.length];
        this.bCol[i3] = c[0]; this.bCol[i3 + 1] = c[1]; this.bCol[i3 + 2] = c[2];
        this.bSize[idx] = 0.20 + Math.random() * 0.34;
        this.bAge[idx] = 0; this.bMaxAge[idx] = 0.75 + Math.random() * 0.85; this.bLife[idx] = 1.0;
      }
      this.burstAlive = true; this._burstDirty = true;
      this.pulseOrigin = O.slice();
      this.pulseAge = 0; this.pulseStrength = 1;
    }
    _updateBurst(dt) {
      if (!this.burstAlive) return;
      let alive = 0;
      for (let i = 0; i < this.burstMax; i++) {
        if (this.bLife[i] <= 0) continue;
        const age = (this.bAge[i] += dt), prog = age / this.bMaxAge[i];
        if (prog >= 1) { this.bLife[i] = 0; continue; }
        this.bLife[i] = 1 - prog; alive++;
        const i3 = i * 3, drag = Math.exp(-dt * 2.1);
        this.bVel[i3] *= drag;
        this.bVel[i3 + 1] = this.bVel[i3 + 1] * drag - 0.75 * dt;
        this.bVel[i3 + 2] *= drag;
        this.bPos[i3] += this.bVel[i3] * dt;
        this.bPos[i3 + 1] += this.bVel[i3 + 1] * dt;
        this.bPos[i3 + 2] += this.bVel[i3 + 2] * dt;
      }
      if (!alive) this.burstAlive = false;   // 收尾那一帧把全 0 再传一次，缓冲区不留残影
      this._burstDirty = true;
    }
    _uploadBurst() {
      const gl = this.gl;
      gl.bindBuffer(gl.ARRAY_BUFFER, this.burstBuf.position); gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.bPos);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.burstBuf.aColor); gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.bCol);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.burstBuf.aSize); gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.bSize);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.burstBuf.aLife); gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.bLife);
      this._burstDirty = false;
    }

    /* ---------- 初始化 GL 资源 ---------- */
    _initGL() {
      const canvas = this.canvas;
      const gl = this.gl = canvas.getContext('webgl2', {
        antialias: false, alpha: false, depth: false, stencil: false,
        premultipliedAlpha: false, preserveDrawingBuffer: false, powerPreference: 'high-performance'
      });
      if (!gl) { this.errors.push('no webgl2'); return; }
      this.half = !!(gl.getExtension('EXT_color_buffer_float') || gl.getExtension('EXT_color_buffer_half_float'));
      this.maxPoint = Math.min(gl.getParameter(gl.ALIASED_POINT_SIZE_RANGE)[1] || 64, 512);
      gl.disable(gl.DEPTH_TEST);
      gl.disable(gl.CULL_FACE);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE);

      /* 主粒子 */
      this.pTree = this._program('tree', G.TREE_VS, G.TREE_FS);
      this.pStar = this._program('star', G.STAR_VS, G.STAR_FS);
      this.pStarP = this._program('starp', STARPART_VS, STARPART_FS);
      this.pBurst = this._program('burst', BURST_VS, BURST_FS);
      this.pSnow = this._program('snow', G.SNOW_VS, G.SNOW_FS);
      this.pRib = this._program('rib', G.RIB_VS, G.RIB_FS);
      this.pExtract = this._program('extract', QUAD_VS, G.POST_FS_EXTRACT);
      this.pBlur = this._program('blur', QUAD_VS, G.POST_FS_BLUR);
      this.pComp = this._program('comp', QUAD_VS, G.POST_FS_COMPOSITE);
      this.pPhoto = this._program('photo', PHOTO_VS, PHOTO_FS);   // [v2.1] 照片层缺了也不影响主景
      this.photoQuad = this._buf(new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]));
      if (!this.pTree || !this.pStar || !this.pSnow || !this.pRib || !this.pComp) return;

      /* 全屏四边形 */
      this.quadBuf = this._buf(new Float32Array([-1, -1, 3, -1, -1, 3]));

      /* 树顶五角星：单个顶点（与参考项目一致） */
      this.starBuf = this._buf(new Float32Array([0, 9.93, 0]));

      /* [v2.7] 树顶星点云 + 爆发火花池 */
      const starPts = buildStarParticles(420);
      this.starPBuf = {
        aStar: this._buf(starPts.star), aHeart: this._buf(starPts.heart), aPhase: this._buf(starPts.phase), aSize: this._buf(starPts.size)
      };
      this.starPN = starPts.count;
      this._initBurst();

      /* 大冰晶 */
      const snow = buildBigSnow();
      this.snowBuf = {
        position: this._buf(snow.position), size: this._buf(snow.size),
        phase: this._buf(snow.phase), speed: this._buf(snow.speed), spin: this._buf(snow.spin)
      };
      this.snowN = snow.size.length;

      /* 绸带 */
      const rib = buildRibbon();
      this.ribBuf = { position: this._buf(rib.position), edge: this._buf(rib.edge), progress: this._buf(rib.progress) };
      this.ribIdx = (function () { const b = gl.createBuffer(); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, b); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, rib.index, gl.STATIC_DRAW); return b; })();
      this.ribN = rib.index.length;

      this.proj = new Float32Array(16);
      this.view = new Float32Array(16);
      this._dummyTex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, this._dummyTex);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4));

      this.setQuality(this.quality, true);
      this.resize();
    }

    /* ---------- 粒子 buffers（切档时重建） ---------- */
    _uploadParticles() {
      const gl = this.gl, P = this.parts;
      if (this.pBuf) for (const k in this.pBuf) gl.deleteBuffer(this.pBuf[k]);
      this.pBuf = {};
      ATTRS.forEach(([attr, field]) => { this.pBuf[attr] = this._buf(P[field]); });
    }

    setQuality(q, force) {
      if (!QUALITY[q]) q = 'medium';
      if (!force && q === this.quality) return;
      this.quality = q;
      const preset = QUALITY[q];
      const scale = this.mobile ? preset.scaleMobile : preset.scaleDesktop;
      const t0 = (global.performance && performance.now) ? performance.now() : Date.now();
      this.parts = buildParticles(scale);
      this.buildMs = ((global.performance && performance.now) ? performance.now() : Date.now()) - t0;
      if (this.gl) this._uploadParticles();
      /* buildParticles 换的是全新的 text/sel（默认全 0），而页面只在开场调一次 setText：
         不重放的话，任何掉帧触发降档的设备都会永久丢掉拼字（实测 9000 颗粒子直接归零）。 */
      if (this._morph) this.setMorphTargets(this._morph.pts, this._morph.budget);
    }

    /* ---------- 尺寸：照搬参考项目的 dpr/maxDim 上限思路 ---------- */
    /* 源项目 :180-182：只有竖屏手机用 22，其余 23 */
    _defaultDistance() { return (this.mobile && this.cssH > this.cssW * 1.1) ? 22.0 : 23.0; }

    // 横屏只拉近树的镜头，散成星云时逐步还原。投影和点击命中共用机位。
    viewDistance() {
      const aspect = (this.cssW || 1) / (this.cssH || 1);
      const zoom = this.mobile
        ? 0.20 * clamp((aspect - 1.15) / 0.4, 0, 1)
        : (this.cssW > 820 ? 0.12 * clamp((aspect - 1.1) / 0.45, 0, 1) : 0);
      return this.distance / (1 + zoom * (1 - clamp(this.scatter || 0, 0, 1)));
    }

    resize() {
      if (!this.gl) return;
      const preset = QUALITY[this.quality];
      const cssW = Math.max(1, this.canvas.clientWidth || this.canvas.parentNode.clientWidth || 1);
      const cssH = Math.max(1, this.canvas.clientHeight || this.canvas.parentNode.clientHeight || 1);
      /* 源项目 :785-789：竖屏↔横屏切换时把机位回到该形态的默认距离 */
      const portraitPhone = this.mobile && cssH > cssW * 1.1;
      if (portraitPhone !== this._portraitPhone) {
        this._portraitPhone = portraitPhone;
        this.targetDistance = this._defaultDistance();
      }
      const dprCap = this.mobile ? Math.min(1.2, preset.maxDpr) : preset.maxDpr;
      let dpr = Math.min(global.devicePixelRatio || 1, dprCap);
      const maxDim = this.mobile ? Math.min(960, preset.maxDim) : preset.maxDim;
      let w = Math.max(1, Math.round(cssW * dpr)), h = Math.max(1, Math.round(cssH * dpr));
      const cap = Math.min(1, maxDim / Math.max(w, h)) * this.renderScale;
      w = Math.max(1, Math.round(w * cap)); h = Math.max(1, Math.round(h * cap));
      if (w === this.renderW && h === this.renderH) return;
      this.canvas.width = w; this.canvas.height = h;
      this.renderW = w; this.renderH = h;
      this.pixelScale = (h * 0.5) / Math.tan((FOV * Math.PI) / 360);
      this._makeTargets(w, h);
    }

    // 只调手机画布的分辨率，保留粒子数量、色彩和高清照片层。连续多秒掉帧才降档。
    _sampleFrame(ms) {
      if (ms <= 0 || ms > 500) return;
      this._fpsAcc += ms;
      this._fpsFrames++;
      if (this._fpsAcc < 1000) return;
      this.fps = this._fpsFrames * 1000 / this._fpsAcc;
      this._fpsAcc = this._fpsFrames = 0;
      if (!this.mobile || this.intro !== 1) return;
      this.slowWindows = this.fps < 26 ? this.slowWindows + 1 : 0;
      this.fastWindows = this.fps > 45 ? this.fastWindows + 1 : 0;
      if (this.dragging || (this.scatter > 0 && this.scatter < 1)) return;
      const scale = this.slowWindows >= 3 ? .86 : this.fastWindows >= 6 ? 1 : this.renderScale;
      if (scale !== this.renderScale) {
        this.renderScale = scale;
        this.slowWindows = this.fastWindows = 0;
        this.resize();
      }
    }

    _texFor(w, h) {
      const gl = this.gl;
      const t = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, t);
      if (this.half) gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, w, h, 0, gl.RGBA, gl.HALF_FLOAT, null);
      else gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      const fb = gl.createFramebuffer();
      gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      return { tex: t, fb, w, h };
    }
    _delTarget(t) { if (!t) return; this.gl.deleteTexture(t.tex); this.gl.deleteFramebuffer(t.fb); }

    _makeTargets(w, h) {
      this._delTarget(this.main); this._delTarget(this.bA); this._delTarget(this.bB);
      this.main = this._texFor(w, h);
      const bw = Math.max(1, w >> 2), bh = Math.max(1, h >> 2);
      this.bA = this._texFor(bw, bh);
      this.bB = this._texFor(bw, bh);
    }

    _resetTheme() {
      this.flowTime = 0;
      // 首轮延长蓝粉停留时间，让每次流光抵达树顶时自动换色已经完成。
      this.themeSeconds = -THEME_HOLD;
      this.themeMix = iceBlend(0);
      this.themeDrag = null;
      this.themeVelocity = 0;
    }

    resetIntro() {
      this._resetTheme();
      this.starBurstDone = false;
      this.starShakeStart = null;
      this._prevIntro = null;
      this.burstAlive = this._burstDirty = false;
      this.bLife.fill(0);
      this.pulseStrength = 0;
      this.photoGate = this.photoGateWant = this.focusMix = 0;
      this.focus = -1;
      for (const p of this.photos) {
        p.alpha = 0;
        p.center = p.base.slice();
      }
    }

    _advanceTheme(dt) {
      if (this.intro === 0) return this._resetTheme();
      // 包括手动换色在内，进照片海后冻结点击时的颜色，树收回后再继续。
      if (!this.treeVisible || this.scatter > 0) return;
      const target = iceBlend(this.themeSeconds);
      if (this.themeMix !== target) {
        // 滑动把时钟定位到目标主题。等颜色追上后再开始计算自动停留时间。
        // 反向滑动先减速再转向。首尾缓动各约 0.12 秒，全程约 1.5 秒。
        const delta = target - this.themeMix;
        const step = Math.min(dt, .12);
        const speed = 1 / (SWIPE_SECONDS - .12);
        const accel = speed / .12;
        const desired = Math.sign(delta) * Math.min(speed, Math.sqrt(2 * accel * Math.abs(delta)));
        this.themeVelocity += clamp(desired - this.themeVelocity, -accel * step, accel * step);
        const move = this.themeVelocity * step;
        this.themeMix = clamp(this.themeMix + move, 0, 1);
        if ((target - this.themeMix) * delta <= 0) {
          this.themeMix = target;
          this.themeVelocity = 0;
        }
      } else if (this.autoSpin && !this.dragging && this.intro === 1) {
        this.themeSeconds += dt;
        this.themeMix = iceBlend(this.themeSeconds);
      }
    }

    /* ---------- 对外状态 ---------- */
    setIntro(p) { this.intro = clamp(p, 0, 1); }
    setIntroYaw(rad) { this.introYaw = +rad || 0; }
    setVisible(v) { this.treeVisible = !!v; }
    setFloorVisible(v) { this.floorVisible = !!v; }
    setSpin(on) { this.autoSpin = on ? ORBIT.spin : 0; if (!on) this.targetYaw = this.yaw; }
    setDragging(n) {
      // 双指缩放结束后，等所有手指离开再接受下一次换色手势。
      if (!n || n > 1) this.themeDrag = null;
      else if (!this.dragging && this.treeVisible && this.scatter === 0) {
        this.themeDrag = { x: 0, y: 0 };
      }
      this.dragging = n | 0;
    }
    orbitOff() { this.autoSpin = 0; this.targetYaw = this.yaw; }

    /* 拖动：dx/dy 是**本次 pointermove 的像素增量**，touch=true 时水平方向取反，
       为的是"手指往哪走、树往哪转"（源项目 :899 yawDir = 鼠标 -1 / 触摸 +1）。
       rotated（横屏）时两个轴互换，与源项目 :900-901 的写法一致。 */
    nudge(dxPx, dyPx, touch, rotated) {
      const dir = touch ? 1 : -1;
      const dYaw = (rotated ? dyPx : dxPx) * ORBIT.yawPx * dir;
      const dPitch = (rotated ? -dxPx : dyPx) * ORBIT.pitchPx;
      this.targetYaw += dYaw;                                  // 不限位：可以一路转过去
      this.targetPitch = clamp(this.targetPitch + dPitch, ORBIT.pitchMin, ORBIT.pitchMax);
      const drag = this.themeDrag;
      if (drag && this.treeVisible && this.scatter === 0 && this.intro > 0) {
        drag.x += dxPx;
        drag.y += dyPx;
        if (Math.hypot(drag.x, drag.y) >= SWIPE_THRESHOLD) {
          // 长拖、折返只算一次。连续滑动按上次目标反转，不用等过渡结束。
          this.themeSeconds = iceBlend(this.themeSeconds) >= .5 ? HALF_CYCLE : 0;
          if (this.themeMix === iceBlend(this.themeSeconds)) this.themeVelocity = 0;
          this.themeDrag = null;
        }
      }
    }
    /* 缩放：kind='pinch' 传 (lastDist - d)，kind='wheel' 传 deltaY；系数与夹取照抄 */
    zoomBy(delta, kind) {
      const k = kind === 'wheel' ? ORBIT.wheelK : ORBIT.pinchK;
      this.targetDistance = clamp(this.targetDistance + delta * k, ORBIT.distMin, ORBIT.distMax);
    }

    /* ---------- 屏幕点 → 世界点：射线与树轮廓求交（v2.0，§4.4 / §13.1 第 11 条） ----------
       旧写法 `x=(nx-0.5)*常数, z=0` 完全无视相机。没轨道时被固定 pose 掩盖着，
       加了拖拽后树一转到侧面，脉冲就会炸在手指之外。现在与 lookAt 用同一套基向量
       把 NDC 反投影成射线，再沿射线找第一个落进"树轮廓圆锥"的点。 */
    cameraBasis() {
      const cp = Math.cos(this.pitch), sp = Math.sin(this.pitch);
      const camYaw = this.yaw + this.introYaw;           // [开场] 与 frame() 同一口径
      const cy = Math.cos(camYaw), sy = Math.sin(camYaw);
      const dv = this.dollyVec();
      const vd = this.viewDistance();
      const eye = [vd * cp * cy + dv[0], this.targetY + vd * sp + dv[1], vd * cp * sy + dv[2]];
      const tx = 0 + dv[0], ty = this.targetY + dv[1], tz = 0 + dv[2];
      let f = [tx - eye[0], ty - eye[1], tz - eye[2]];
      const fl = Math.hypot(f[0], f[1], f[2]) || 1;
      f = [f[0] / fl, f[1] / fl, f[2] / fl];
      // right = normalize(cross(f, up))，up=(0,1,0) → cross = (-fz, 0, fx)
      let rx = -f[2], rz = f[0];
      let rl = Math.hypot(rx, rz);
      if (rl < 1e-6) { rx = 1; rz = 0; rl = 1; }        // 正上/正下俯视时退化，给个固定右轴
      rx /= rl; rz /= rl;
      // up = normalize(cross(right, forward))，right/f 已单位化且垂直 → up 也是单位向量
      const r = [rx, 0, rz];
      let ux = r[1] * f[2] - r[2] * f[1], uy = r[2] * f[0] - r[0] * f[2], uz = r[0] * f[1] - r[1] * f[0];
      const ul = Math.hypot(ux, uy, uz) || 1;
      return { eye, f, r, u: [ux / ul, uy / ul, uz / ul] };
    }
    pick(nx, ny) {
      const b = this.cameraBasis();
      const aspect = this.renderW / this.renderH;
      const tanH = Math.tan((FOV * Math.PI) / 180 / 2);
      const ndcX = nx * 2 - 1, ndcY = 1 - ny * 2;
      let dx = b.f[0] + b.r[0] * ndcX * tanH * aspect + b.u[0] * ndcY * tanH;
      let dy = b.f[1] + b.r[1] * ndcX * tanH * aspect + b.u[1] * ndcY * tanH;
      let dz = b.f[2] + b.r[2] * ndcX * tanH * aspect + b.u[2] * ndcY * tanH;
      const dl = Math.hypot(dx, dy, dz) || 1; dx /= dl; dy /= dl; dz /= dl;
      // 步进找第一个"进入轮廓"的点，再二分收敛；步长 0.15 世界单位 ≈ 屏幕几个像素
      const STEP = 0.15, FAR = this.viewDistance() + BASE_R * 3;
      let prev = null;
      for (let x = 0.4; x < FAR; x += STEP) {
        const px = b.eye[0] + dx * x, py = b.eye[1] + dy * x, pz = b.eye[2] + dz * x;
        const inside = (py > BOTTOM - 0.35 && py < HEIGHT + 0.7 &&
                        Math.hypot(px, pz) <= ORBIT.radiusAt(clamp(py, BOTTOM, HEIGHT)));
        if (inside) {
          if (!prev) prev = [b.eye[0], b.eye[1], b.eye[2], 0];
          let lo = prev[3], hi = x;
          for (let i = 0; i < 14; i++) {
            const m = (lo + hi) / 2;
            const mx = b.eye[0] + dx * m, my = b.eye[1] + dy * m, mz = b.eye[2] + dz * m;
            const in2 = (my > BOTTOM - 0.35 && my < HEIGHT + 0.7 &&
                         Math.hypot(mx, mz) <= ORBIT.radiusAt(clamp(my, BOTTOM, HEIGHT)));
            if (in2) hi = m; else lo = m;
          }
          const t = (lo + hi) / 2;
          return [b.eye[0] + dx * t, clamp(b.eye[1] + dy * t, BOTTOM, HEIGHT + 0.4), b.eye[2] + dz * t];
        }
        prev = [b.eye[0] + dx * x, b.eye[1] + dy * x, b.eye[2] + dz * x, x];
      }
      return null;                       // 打空：点黑处不该有任何反馈
    }

    /* 点击涟漪：只在真的点到树时发；返回是否命中（2D 回退路径靠这个决定要不要补一簇星屑） */
    pulse(nx, ny) {
      if (!this.gl) return false;
      const w = this.pick(nx, ny);
      if (!w) return false;
      this.pulseOn = true;
      this.pulseOrigin = w;
      this.pulseAge = 0; this.pulseStrength = 1;
      return true;
    }
    /* ---------- [v2.1] 星云中的文字 ----------
       采样走的是页面里已经验证过的那套"栅格化再读像素"（跟 2D 拼字同一思路），
       但**与屏幕尺寸无关**：先按固定字号画进离屏 canvas，再把像素坐标归一化成
       "字面局部平面坐标"（x 右 / y 上，单位=世界单位），最后由着色器用
       transpose(mat3(view)) 把它转成相机正对的世界坐标。所以拖到任何角度字都读得出。 */
    sampleText(lines, opt) {
      const per = opt.charPx || 150, step = opt.step || 3, maxPts = opt.maxPts || 20000;
      const fontOf = (px) => '400 ' + px + 'px ' + (opt.font || '"XMasTitle", serif');
      /* [v2.24] 字形倾斜（度，斜体感）：画字时对 ctx 做剪切（shear），锚点位置不动、
         字头往右倒；用户明确"字体斜一点点，不是正片斜"——不再整块旋转采样点。 */
      const slant = Math.tan((opt.slant || 0) * Math.PI / 180);
      /* [v2.25] 首字放大（花体首字母，用户："这个'T'要大一点"）：bigFirst=倍数。
         首字按大号字量宽，本行后续字符整体右移让位；大首字可能顶出原画布上沿，
         按其实测 ascent 补 padTop，采样后再把整块的中心抬回去。 */
      const big = opt.bigFirst > 1 ? opt.bigFirst : 1;
      const lead = big > 1 ? (lines[0] || '').charAt(0) : '';
      /* [v2.28] 大首字可单独指定字体（leadFont）：sampleText 只对首字用 leadFont 画，
         其余字符仍用 font。用户要为大 T 单独挑一款字体（"不要手绘，多找字体看看"）。 */
      const fontOfLead = opt.leadFont ? (px) => '400 ' + px + 'px ' + opt.leadFont : null;
      const c = document.createElement('canvas');
      let g = c.getContext('2d');
      g.font = fontOf(per);
      const ws = lines.map(l => g.measureText(l).width);
      let leadAdv = 0, padTop = 0;
      if (lead){
        g.font = (fontOfLead || fontOf)(Math.round(per * big));
        const lm = g.measureText(lead);
        leadAdv = lm.width;
        const asc = lm.actualBoundingBoxAscent || per * big * 0.8;   // 相对锚点（textBaseline）的高度
        padTop = Math.max(0, Math.ceil(asc - per * 0.95));
        g.font = fontOf(per);
        ws[0] = leadAdv + g.measureText(lines[0].slice(1)).width;    // 首行实际宽度
      }
      /* 画布取"最宽一行 + 左右各留半个字"，高度按行数排；改尺寸会重置 context，所以下面重新取一次 */
      const W = Math.max(1, Math.ceil(Math.max.apply(null, ws)) + per);
      const H = Math.ceil(per * 1.5 * lines.length + per * 0.4) + padTop;
      c.width = W; c.height = H;
      g = c.getContext('2d');
      g.font = fontOf(per);
      /* [v2.23] 左对齐：两行从同一条左边起排（用户要求"To 和下面的圣字对齐"） */
      g.textAlign = 'left'; g.textBaseline = 'middle'; g.fillStyle = '#fff';
      lines.forEach((l, i) => {
        const by = per * 0.95 + padTop + i * per * 1.5;
        /* 剪切后再画：基线 x 不变、字头右移；半字宽留白容纳偏移，不裁切 */
        if (slant) g.setTransform(1, 0, -slant, 1, slant * by, 0);
        if (i === 0 && lead){
          if (fontOfLead){
            g.font = fontOfLead(Math.round(per * big));
            g.fillText(lead, per * 0.5, by);
          } else {
            g.font = fontOf(Math.round(per * big));
            g.fillText(lead, per * 0.5, by);
          }
          g.font = fontOf(per);
          g.fillText(l.slice(1), per * 0.5 + leadAdv, by);
        } else {
          g.fillText(l, per * 0.5, by);
        }
      });
      if (slant) g.setTransform(1, 0, 0, 1, 0, 0);
      const d = g.getImageData(0, 0, W, H).data;
      /* 像素 → 世界单位：整块文字横向取 worldWidth，纵向按画布宽高比同倍换算，
         这样字不会被拉扁（画得越宽字越大，跟屏幕尺寸无关）。 */
      const ww = opt.worldWidth || 7.2, wh = ww * (H / W);
      const offY = padTop * 0.5 * ww / W;     // 补的上边距把内容中心压低了 padTop/2 px，采样时抬回
      /* [v2.18] 超预算时按二维网格规则抽稀（每 cs×cs 块取最亮像素），点阵整齐、
         笔画边界利落；随机洗牌抽稀会成团出洞，字边看着就毛。 */
      const collect = (cs) => {
        const pts = [];
        let _x0 = 1e9, _x1 = -1e9, _y0 = 1e9, _y1 = -1e9;               // [v2.5] 分栏排版要知字的真实外框（世界单位，未缩）
        for (let y = 0; y < H; y += cs) {
          for (let x = 0; x < W; x += cs) {
            let bx = x, by = y, bv = 0;                // 取格内最 alpha 的像素中心，笔画更实
            for (let j = 0; j < cs && y + j < H; j++)
              for (let i2 = 0; i2 < cs && x + i2 < W; i2++) {
                const v = d[((y + j) * W + (x + i2)) * 4 + 3];
                if (v > bv) { bv = v; bx = x + i2; by = y + j; }
              }
            if (bv < 130) continue;
            const _x = (bx / W - 0.5) * ww, _y = (0.5 - by / H) * wh + offY;
            if (_x < _x0) _x0 = _x; if (_x > _x1) _x1 = _x; if (_y < _y0) _y0 = _y; if (_y > _y1) _y1 = _y;
            pts.push([_x, _y, bv / 255]);
          }
        }
        return { pts, ext: { x0: _x0, x1: _x1, y0: _y0, y1: _y1 } };
      };
      let grid = collect(step);
      if (grid.pts.length > maxPts) {
        /* round 而不是 ceil：ceil 会一路顶到上一档（k=4 只剩 4000 点，撒芝麻），
           round 取最近档，目标 6800 → k=3 ≈ 7200 点，密度就够连成实心笔画了 */
        grid = collect(step * Math.max(2, Math.round(Math.sqrt(grid.pts.length / maxPts))));
      }
      const pts = grid.pts;
      this.textExtent = grid.ext;   // [v2.5] 给分栏排版用的字外框
      return pts;
    }

    /* 写进两个 attribute：先数一遍"能参与散开的粒子"（着色器里 kind 4/5/12 不参与星云 morph，
       所以它们也不能归字，否则会钉在原地不动），再按预算均匀取点。 */
    setMorphTargets(pts, budget) {
      if (!this.gl || !this.parts || !Array.isArray(pts) || !pts.length) return 0;
      const n = this.parts.count, k = this.parts.kind, text = this.parts.text, sel = this.parts.sel;
      /* 能归字的粒子要同时满足两件事，踩过一次才知道两条都得写：
         ① 着色器的星云 morph 不管 kind 4/5/12（背景星、雪花那几层不参与散开），选它们等于钉在原地；
         ② 金色底座盘那五层（0/6/7/13/14）在星云态会被 u_floorVisible=0 **整批剔除**
            —— 上一版字一片空白就是因为 9000 颗粒子里大半抽到了它们，粒子直接被 return 掉了。 */
      const ok = (kk) => kk !== 4 && kk !== 5 && kk !== 12 &&
                        kk !== 0 && kk !== 6 && kk !== 7 && kk !== 13 && kk !== 14;
      let eligible = 0;
      for (let i = 0; i < n; i++) if (ok(k[i])) eligible++;
      const want = Math.min(budget || 9000, eligible);
      const stride = Math.max(1, Math.floor(eligible / want));
      sel.fill(0);
      let seen = 0, used = 0;
      for (let i = 0; i < n && used < want; i++) {
        if (!ok(k[i])) continue;
        if ((seen++ % stride) !== 0) continue;
        const p = pts[used % pts.length];
        /* [v2.18] 抖动收紧（原来 0.075/0.03，字边缘被抖出 ±1.5~3.7px 的毛边）；
           笔画要靠采样点本身的密度连成实心，不能再靠抖。 */
        const jit = used >= pts.length ? 0.035 : 0.014;
        const o = i * 3;
        text[o] = p[0] + (Math.random() - 0.5) * jit * 2;
        text[o + 1] = p[1] + (Math.random() - 0.5) * jit * 2;
        text[o + 2] = (Math.random() - 0.5) * 0.30;       // 厚度：字不是一个平面，绕过去时才有体积
        sel[i] = 1; used++;
      }
      this.textInfo = { lines: this.textInfo.lines, points: pts.length, picked: used };
      this._morph = { pts, budget };          // 留着给 setQuality 重放（切档会重建这两个缓冲）
      this._textDirty = true;
      return used;
    }

    setText(lines, opt) {
      const arr = Array.isArray(lines) ? lines : String(lines || '').split('\n');
      const clean = arr.map(x => String(x)).filter(Boolean);
      if (!clean.length) return 0;
      const pts = this.sampleText(clean, opt || {});
      this.textInfo.lines = clean.length;
      /* 点数是 sampleText 的网格抽稀定的，这里全量使用：若按 budget 截，pts 是
         扫描序，截出来的只有信的上半截（v2.16 踩过的坑） */
      const used = this.setMorphTargets(pts, pts.length);
      this.textInfo.lines = clean.length;
      return used;
    }

    /* ---------- [v2.1] 星云中的照片 ----------
       位置在世界系里固定（拖树有真视差），用黄金角壳层散布：半径 7.4–10.6、高度 1.8–8.6，
       尽量让开中央那条"字带"；万一还是压在字前面，就压暗它而不是挪位——挪会跳。 */
    setPhotos(list) {
      const gl = this.gl;
      if (!gl || !this.pPhoto || !Array.isArray(list)) return 0;
      // 纯访客相册新增照片时，按 URL 移交已有纹理，不让整片星云重新下载和闪烁。
      const reusable = new Map();
      for (const old of this.photos) {
        old.cancelLoad?.();
        if (!old.tex) continue;
        if (reusable.has(old.src)) gl.deleteTexture(old.tex);
        else reusable.set(old.src, old);
      }
      this.photos = []; this.focus = -1; this.focusMix = 0;
      const GA = 2.39996323;
      const n = Math.min(this.photoMax, list.length);
      // 只放大世界坐标中 XZ 平面的半径，保留原来的角度、高度和远近透视。
      const ringScale = 1.12;
      const spread = clamp((n - 12) / 62, 0, 1);
      const sizeK = clamp(Math.sqrt(14 / Math.max(1, n)), 0.72, 1);   // [v2.3] 收缩地板从 0.5 提到 0.72
      list.slice(0, this.photoMax).forEach((raw, i) => {
        const p = typeof raw === 'string' ? { src: raw } : raw;
        const a = i * GA + 0.6;
        const smallAlbum = p.guest && n <= 3;
        const radius = smallAlbum ? 2.6 : 8.8 + 3.0 * (0.5 + 0.5 * Math.sin(i * 1.7 + 0.4)) + 3.4 * spread * ((i % 3) / 2);
        const rr = radius * ringScale;
        /* 字占的是 y≈3.4–7.5 那条带（camera-facing），所以照片只排**上/下两条带**。
           上一版按 1.8–8.6 均匀撒，好几张正好压在字后面，看着像一堵灰墙。
           剩下的偶发遮挡交给每帧 shade（挡字就压暗）——不靠挪位，挪会跳。 */
        const up = (i % 2 === 0);
        const ph = (i * 0.2113 + 0.17) % 1;
        const yy = smallAlbum ? [10.3, -.65, 12.7][i]
                      : up ? (8.5 + (1.1 + 4.2 * spread) * ph)          // 上带：12 张时 8.5–9.6，74 张时 8.5–13.8
                      : (0.45 + (1.25 + 1.4 * spread) * ph);        // 下带：贴着金色尘盘，不往 y<0 掉
        const sc = (0.86 + 0.34 * (0.5 + 0.5 * Math.sin(i * 2.7 + 1.1))) * sizeK;
        const rec = { sc,
          src: p.src, caption: p.caption || '', date: p.date || '',
          base: [Math.cos(a) * rr, yy, Math.sin(a) * rr],
          center: [Math.cos(a) * rr, yy, Math.sin(a) * rr],
          size: [this.photoW * sc, this.photoW * sc / this.photoAspect],
          aspect: 0, uv: [1, 1, 0, 0], tex: null, alpha: 0, fade: 0, shade: 1,
          loading: false, priority: !!p.priority, next: null, bad: 0, onScreen: false, depth: 1e9, offFrames: 0, i
        };
        const old = reusable.get(p.src);
        if (old) {
          rec.tex = old.tex; rec.aspect = old.aspect; rec.fade = old.fade;
          reusable.delete(p.src);
        }
        this.photos.push(rec);                      // 注意：**这里不 new Image()**，交给 streamPhotos
      });
      for (const old of reusable.values()) gl.deleteTexture(old.tex);
      this.nextPhotoCheck = 0;
      return this.photos.length;
    }
    /* 只在"这一张要用"时才下载 + 解码 + 上传；上传完就把 Image 扔掉，
       否则浏览器那份解码位图和 GPU 纹理会各存一份（同样的 2.6MB 翻两倍）。 */
    _photoLoad(rec) {
      if (rec.loading || rec.bad || (rec.retryAt && performance.now() < rec.retryAt)) return false;
      const next = rec.next;
      if (next && this.focus === rec.i) return false;
      // 第一次轮播可能早于本地图加载。访客图失败时先补本地图，再重试换图。
      const fallback = next && !rec.tex && rec.tries > 0 && !rec.fallbackFailed;
      const src = next && !fallback ? next.src : rec.src;
      const im = new Image();
      rec.loading = true;
      // 成功、失败、超时、换图共用一次收尾。迟到的回调不能覆盖新照片。
      const finish = () => {
        if (rec.cancelLoad !== cancel) return false;
        clearTimeout(timeout);
        im.onload = im.onerror = null;
        rec.cancelLoad = null;
        rec.loading = false;
        return true;
      };
      const cancel = () => {
        if (finish()) im.removeAttribute('src');
      };
      rec.cancelLoad = cancel;
      const failed = () => {
        if (!finish()) return;
        im.removeAttribute('src');
        if (fallback) { rec.fallbackFailed = true; return; }
        rec.tries = (rec.tries || 0) + 1;
        if (rec.tries >= 5) {
          rec.bad = 1;
          return;
        }
        rec.retryAt = performance.now() + 400 * rec.tries;
      };
      const timeout = setTimeout(failed, PHOTO_TIMEOUT_MS);
      im.onload = () => {
        if (rec.cancelLoad !== cancel) return;
        if (next && this.focus === rec.i) return cancel();
        let made;
        try { made = this._texOf(im); } catch (_) { failed(); return; }
        if (!made) { failed(); return; }
        finish();
        if (rec.tex) this.gl.deleteTexture(rec.tex);
        rec.tex = made.tex;
        rec.aspect = made.aspect;
        rec.size[1] = 0;
        rec.uv = [1, 1, 0, 0];
        if (fallback) return;
        rec.retryAt = rec.tries = 0;
        if (next) {
          rec.next = null;
          rec.src = src;
          rec.date = next.date;
          rec.caption = next.caption;
          next.commit?.();
        }
      };
      im.onerror = failed;
      if (/^https?:/i.test(src)) im.crossOrigin = 'anonymous';
      im.src = src;
      return true;
    }
    /* 照片平行于屏幕，中心和四角深度相同，只需投影一次。 */
    _rectOf(p) {
      const b = this.basis;
      if (!b) return null;
      const c = this._project(p.center);
      if (!c) return null;
      const hw = this.proj[0] * p.size[0] * this.cssW / (4 * c.w);
      const hh = this.proj[5] * p.size[1] * this.cssH / (4 * c.w);
      return { sx: c.sx, sy: c.sy, hw, hh, depth: c.w,
               on: c.sx > -hw && c.sx < (this.cssW || 1) + hw && c.sy > -hh && c.sy < (this.cssH || 1) + hh };
    }
    streamPhotos(preview) {
      const gl = this.gl;
      if (!gl || !this.photos.length || !this.basis || this.errors.length) return;
      // 树还在展示时只做低频预取；一开始散开立即按当前视野补图。
      const now = performance.now();
      if (preview && now < this.nextPhotoCheck) return;
      this.nextPhotoCheck = now + 180;
      const net = global.navigator?.connection;
      const slow = net?.saveData || ['slow-2g', '2g', '3g'].includes(net?.effectiveType);
      const concurrency = slow ? 2 : preview ? 3 : 6;
      const warmLimit = slow ? 4 : this.intro < .8 ? 6 : this.mobile ? 12 : 18;
      const cand = [];
      let pending = 0, resident = 0;
      for (const p of this.photos) {
        if (p.loading) pending++;
        if (p.tex) resident++;
        const r = this._rectOf(p);
        p.onScreen = !!(r && r.on); p.depth = r ? r.depth : 1e9;
        p.pxH = r ? r.hh : 0; p.pxW = r ? r.hw : 0;        // 屏幕上的半高/半宽，shade 要用
        if (p.onScreen) cand.push(p);
      }
      cand.sort((a, b) => (a.tries || 0) - (b.tries || 0) || a.depth - b.depth);
      const want = cand.slice(0, this.photoBudget);
      if (this.focus >= 0 && this.photos[this.focus]) want.unshift(this.photos[this.focus]);  // 放大那张永远要在
      const need = new Set(want);
      // 已显示过的图以及刚上传的固定槽位，离屏时也及时完成替换。
      if (this.photos.length <= this.photoBudget) {
        for (const p of this.photos) if (p.next) need.add(p);
      }
      // 同时在途的请求也有上限；失败退避中的格子不占用本帧预算。
      let room = Math.min(this.photoUp, concurrency - pending);
      let slots = Math.min(warmLimit, this.photoBudget) - resident - pending;
      for (const p of need) {
        if (room <= 0) break;
        if (p.tex && !p.next) continue;
        if (preview && !p.tex && slots <= 0 && !(p.next?.priority || p.priority)) continue;
        if (this._photoLoad(p)) {
          room--;
          if (!p.tex) slots--;
        }
      }
      /* 释放要有硬顶：只靠"离开屏幕 75 帧"这种软条件，快速转一圈就能把 74 张全留在显存里
         （实测峰值 73 ≈ 190MB，等于没做流送）。所以这里每帧先按"不在需要列表里、且离得最远"的顺序
         清，清到不超过预算为止，另外再留一点宽限（20 帧）免得卡片边缘来回抖动。 */
      const held = [];
      for (const p of this.photos) if (p.tex) { if (need.has(p)) p.offFrames = 0; else p.offFrames++; held.push(p); }
      if (held.length > this.photoBudget) {
        held.sort((a, b) => b.depth - a.depth);                  // 远的先赶出去
        let dn = 0;
        for (const p of held) {
          if (held.length - dn <= this.photoBudget) break;
          if (need.has(p)) continue;
          if (p.offFrames < 20 && held.length - dn <= this.photoBudget + 6) continue;   // 除非超预算太多，否则不硬抢刚出屏的
          gl.deleteTexture(p.tex); p.tex = null; p.offFrames = 0; dn++;
          if (dn >= this.photoDown) break;
        }
      }
    }
    setPhotoBudget(n) { this.photoBudget = Math.max(4, Math.min(64, n | 0)); }
    /* ---------- [轮播] 换一张卡的内容，**不动位置** ----------
       星云的布局是"序号 i → 黄金角壳层上的一个格子"，位置、半径、收缩全由 i 和张数决定。
       所以访客图上线只能**同格换 src**：张数一改 spread/sizeK 就重算，整片星河会集体挪位
       （用户要的是"顶掉现有的那一张"，不是"重新排一遍"）。
       另外新图**先加载、拿到纹理再换**，不要先清 rec.tex——清了就有一段"空框"，
       在缓慢的手机上就是一块突然消失的照片。 */
    swapPhoto(i, item) {
      const rec = this.photos[i];
      if (!rec || !item?.src || this.errors.length) return false;
      if (rec.next?.src === item.src && !rec.bad) return true;
      rec.cancelLoad?.();
      this.nextPhotoCheck = 0;
      rec.bad = rec.tries = rec.retryAt = 0;
      rec.fallbackFailed = false;
      if (rec.src === item.src) {
        rec.next = null;
        rec.date = item.date || '';
        rec.caption = item.caption || '';
        item.commit?.();
        return false;
      }
      // 保留旧纹理直到新图可用。
      rec.next = item;
      return true;
    }
    /* 把一张解码好的位图做成带 mipmaps 的纹理；尺寸裁到"够用就好"（原注释见下）。 */
    _texOf(im) {
      const gl = this.gl;
      if (!gl || this.errors.length) return null;
      const iw = im.naturalWidth || im.width, ih = im.naturalHeight || im.height;
      if (!iw || !ih) return null;
      const aspect = iw / ih;
      const t = this._texFrom(iw, ih, im);
      return t ? { tex: t, aspect } : null;
    }
    _texFrom(iw, ih, im) {
      const gl = this.gl;
      if (!gl || this.errors.length) return null;
      // 星云只用小纹理，横竖图统一按长边缩放，高清层单独加载原图。
      let src = im, sw = iw, sh = ih;
      const scale = this.photoEdge / Math.max(iw, ih);
      if (scale < 1) {
        try {
          const cv = document.createElement('canvas');
          sw = Math.max(1, Math.round(iw * scale));
          sh = Math.max(1, Math.round(ih * scale));
          cv.width = sw; cv.height = sh;
          const g2 = cv.getContext('2d');
          if (g2) { g2.drawImage(im, 0, 0, sw, sh); src = cv; }
        } catch (_) { src = im; sw = iw; sh = ih; }
      }
      const t = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, t);
      gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);        // 不翻转会上下颠倒（踩过）
      try {
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src);
      } catch (error) {
        gl.deleteTexture(t);
        throw error;
      } finally {
        gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
      }
      if (src !== im && src.width) { src.width = 0; src.height = 0; }   // 上传完就把画布放掉
      gl.generateMipmap(gl.TEXTURE_2D);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      return t;
    }
    /* 放大的目标尺寸：落在相机正前方 dd 处，按"水平 84% 屏宽 / 垂直 60% 屏高"的盒子收，
       于是横图吃满宽、竖图吃满高，跟张数与 sizeK 完全无关。 */
    _focusSize(ar) {
      const dd = Math.max(4.2, this.viewDistance() - 9.5);
      const tanH = Math.tan((FOV * Math.PI / 180) / 2);
      const aspect = (this.renderW || 9) / (this.renderH || 16);
      const boxW = 2 * tanH * aspect * dd * this.focusBox[0], boxH = 2 * tanH * dd * this.focusBox[1];   // 与 #sky 高清层同一个盒子
      const w = Math.min(boxW, boxH * ar);
      return [w, w / ar];
    }
    setPhotoGate(v) { this.photoGateWant = clamp(typeof v === 'number' ? v : 0, 0, 1); }
    /* [v2.1] 供页面/自检取证：每张照片当前在屏幕上的像素框（与 pickPhoto 同一条数学） */
    photoRects() {
      return this.photos.map((p, i) => {
        const r = this._rectOf(p);
        return { i, sx: r ? Math.round(r.sx) : null, sy: r ? Math.round(r.sy) : null,
                 hw: r ? Math.round(r.hw) : 0, hh: r ? Math.round(r.hh) : 0,
                 on: !!(r && r.on), alpha: +p.alpha.toFixed(3), shade: +p.shade.toFixed(2),
                 tex: p.tex ? 1 : (p.loading ? 0.5 : 0) };
      });
    }
    focusPhoto(i) { this.focusReady = false; this.focus = (i >= 0 && i < this.photos.length) ? i : -1; }
    setViewport(w, h) { this.cssW = w; this.cssH = h; }

    updatePhotos(dt) {
      this.photoGate += (this.photoGateWant - this.photoGate) * (1 - Math.exp(-dt * 4.5));
      this.focusMix += ((this.focus >= 0 ? 1 : 0) - this.focusMix) * (1 - Math.exp(-dt * 5.5));
      for (let i = 0; i < this.photos.length; i++) {
        const p = this.photos[i];
        /* [v2.43] 纹理到位后淡入 0.18s，别再"啪"地蹦出来；丢纹理时也快速收掉。
           这样即便偶发一次驱逐/重传，看到的也是柔和过渡而不是闪一下。 */
        const wantF = p.tex ? 1 : 0;
        p.fade += (wantF - p.fade) * (1 - Math.exp(-dt / (wantF ? 0.18 : 0.10)));
        p.alpha = clamp(this.photoGate - 0.06, 0, 1) * p.fade * 0.8;   // 平时八分，放大的时候才给满
        const dim = 1 - 0.78 * this.focusMix;
        const ar = p.aspect || this.photoAspect;
        /* [v2.39] 尺寸规则从"面积守恒"改成"固定高度、宽度跟着照片比例走"。
           面积守恒下 2.2:1 的横图被算成 1.7w0 宽 × 0.78w0 高的细条（用户："横屏的图片太小"），
           而竖图被拉成 1.7w0 高的大块（"竖屏的又太大"）。
           [v2.40] 相框撤掉，比例回到照片本身，整体收小。
           [v2.41] 用户："横图再小一点点，那两张不是横图的要大一点点"——高度系数按比例分档：
           竖图档 0.82、2.2:1 横图档 0.70，中间线性过渡。这样横图比 v2.40 再收 5%，
           两张竖图放大 11%（面积 +23%，它们本来就是细条，长一点才看得清）。
           [v2.42] 用户："这两张还是要更大"——竖图档 0.82 → 1.05（+28%，面积 +49%），
           横图档 0.70 不动。竖图比例固定，放大就只能变高，所以这两张会明显修长；
           它们各自只出现一次，压到别的照片也不至于连成一片。
           [v2.44] 用户："还是不够大，再大再大"——竖图档 1.05 → 1.55（再 +48%，高度是横图档的 2.2 倍），
           横图档 0.70 仍然不动。竖图比例固定，继续放大只会更高更修长，这是照片本身的形状。 */
        const tK = cl((ar - 0.8) / 1.4, 0, 1);            // 0 = 竖图档，1 = 2.2:1 横图档
        const kH = 1.55 - 0.85 * tK;
        const w0 = this.photoW * p.sc * (1 - 0.14 * this.focusMix);
        let ch = w0 * kH, cw = ch * ar;
        /* 放大：**必须按屏幕算**，不能把缩略图尺寸乘个系数——
           74 张时单张缩到 sizeK≈0.5，乘 1.62 也只占屏幕一半宽，截图里的字根本读不清。 */
        if (this.focus === i) {
          const fs = this._focusSize(ar), m = this.focusMix;
          cw = cw + (fs[0] - cw) * m; ch = cw / ar;
          /* [v2.3] 放大到后半程交给 #sky 上的高清 2D 层去贴（GL 场景缓冲只有画布的 20–35%，
             照片一到放大就糊成一片）。这里同步淡出，两层交叉，交接看不出来；收回时反着走。
             指数 1.5 而不是线性：线性时 mix=0.9 还剩 10%，那 10% 会在高清卡片底下漏出一圈鬼影。 */
          /* [v2.53] 1.5 → 1.9：收尾阶段 GL 那张还剩 1–2% 不透明度，它会跟着相机自转
             继续缓慢漂移，压在高清层下面就是一层"会动的残影"（看着像轻微抖）。指数加大后
             它在 m≈0.9 就掉到 0.1% 以下，落定时画面是真正干净的。 */
          if (this.focusReady) p.alpha *= Math.pow(1 - this.focusMix, 1.9);
        } else p.alpha *= dim;
        p.size[0] = cw; p.size[1] = ch;
      }
    }
    /* 某个深度上的"半屏宽"是多少世界单位：FOV 是竖直的，水平要乘宽高比 */
    worldHalfW(depth) {
      const aspect = (this.renderW || 9) / (this.renderH || 16);
      return Math.tan((FOV * Math.PI) / 180 / 2) * Math.max(0.5, depth) * aspect;
    }
    worldHalfH(depth) {                                  // 竖直 FOV，所以半屏高不用乘宽高比
      return Math.tan((FOV * Math.PI) / 180 / 2) * Math.max(0.5, depth);
    }
    eyeDist(pt) {
      const b = this.basis; if (!b) return this.viewDistance();
      return Math.hypot(pt[0] - b.eye[0], pt[1] - b.eye[1], pt[2] - b.eye[2]);
    }
    setTextPan(f) { this.textPan = clamp(typeof f === 'number' ? f : 0, -1, 1); }
    /* [v2.4] 分栏的正解是**移动相机**，不是移动字。
       把 u_textCenter 横向挪会把字推离视轴、进到投影的斜视角里，实测直接压成两条横杠；
       而 dolly 是整个机位沿相机右轴平移——世界里的树、星云、字都保持原样，只是画面上
       一起往左走，透视、字号、笔画都不受影响。单位是"目标深度处的半屏宽"比例。 */
    setDolly(f) { this.dolly = clamp(typeof f === 'number' ? f : 0, -1, 1); }
    setTextScale(f) { this.textScale = clamp(typeof f === 'number' ? f : 1, 0.3, 2); }   // 手机分栏时缩小整块字
    dollyVec() {
      if (!this.dolly) return [0, 0, 0];
      const dx = this.dolly * this.worldHalfW(this.viewDistance());
      const camYaw = this.yaw + this.introYaw;           // [开场] 相机右轴跟着开场偏航走
      return [Math.sin(camYaw) * dx, 0, -Math.cos(camYaw) * dx];   // 世界系里的相机右轴
    }
    setPhotoPan(f) { this.photoPan = clamp(typeof f === 'number' ? f : 0, -1, 1); }
    setPhotoPanY(f) { this.photoPanY = clamp(typeof f === 'number' ? f : 0, -1, 1); }   // [v2.6] 横图放字带上方，需要竖向落点
    setFocusBox(w, h) {                                    // 页面 layout() 会按横竖屏调用
      this.focusBox = [clamp(w || 0.92, 0.2, 0.98), clamp(h || 0.7, 0.2, 0.96)];
    }
    /* 平移后的文字中心：分栏平移与"挡字压暗"都以它为准，两处不能各算各的 */
    textAnchor() {
      const c = this.textCenter || [0, 5.45, 0];
      if (!this.basis || !this.textPan) return c.slice();
      const px = this.textPan * this.worldHalfW(this.eyeDist(c)), b = this.basis;
      return [c[0] + b.r[0] * px, c[1] + b.r[1] * px, c[2] + b.r[2] * px];
    }
    /* 挡字的照片压暗：在相机空间里跟字的重叠区比一下 */
    shadePhotos() {
      if (!this.basis) return;
      const b = this.basis, c = this.textAnchor();
      for (const p of this.photos) {
        const d = [p.center[0] - c[0], p.center[1] - c[1], p.center[2] - c[2]];
        const ax = Math.abs(d[0] * b.r[0] + d[1] * b.r[1] + d[2] * b.r[2]);
        const ay = Math.abs(d[0] * b.u[0] + d[1] * b.u[1] + d[2] * b.u[2]);
        const ox = clamp(1 - (ax - 3.4) / 2.0, 0, 1), oy = clamp(1 - (ay - 2.2) / 1.6, 0, 1);
        p.shade = 1 - 0.86 * Math.min(1, ox * oy) * clamp(this.textAmount || 0, 0, 1);
        /* [v2.2.1] 离镜头近的卡片会糊成一面墙（竖版截图尤其明显：半屏高的一块灰板压在角标上）。
           所以再按"占屏幕多大"压一道：半高超过屏高 18% 就开始淡，到 32% 只剩两成半。
           正在放大那张不压——它就是要点开看的，大小本来就是目的。 */
        if (this.focus !== p.i) {
          /* 门限要按"当前机位"归一化，否则拉近（distance 12）时所有卡片都变大、整片照片墙会集体淡没。
             以 23（默认机位）为基准：相机近了，屏幕占比自然也变大，但不该因此被压暗。 */
          const norm = (this.cssH || 1) * clamp(this.viewDistance() / 23, 0.45, 2.4);
          const big = clamp((p.pxH / norm - 0.17) / 0.20, 0, 1);                // 卡片加大了，门限跟着抬
          p.shade *= 1 - 0.85 * big;                                            // 只压"糊到脸上的墙"，不压正常近景
        }
      }
    }
    /* 画在粒子**之前**：粒子是加法混合，盖在照片上正好像"隔着星尘看照片"；
       反过来先画粒子就会被照片的 alpha 混合整片擦掉。context 没有深度缓冲（depth:false），
       所以远近靠绘制顺序解决：先远后近。 */
    _drawPhotos(gl) {
      const PH = this.pPhoto, b = this.basis;
      if (!PH || !b || !this.photos.length || this.photoGate <= .06) return;
      const list = this.photos.filter(p => p.alpha > 0.004 && p.tex && (p.onScreen || p.i === this.focus));
      if (!list.length) return;
      list.sort((x, y) => (
        (b.eye[0] - y.center[0]) ** 2 + (b.eye[1] - y.center[1]) ** 2 + (b.eye[2] - y.center[2]) ** 2) -
        ((b.eye[0] - x.center[0]) ** 2 + (b.eye[1] - x.center[1]) ** 2 + (b.eye[2] - x.center[2]) ** 2));
      const f = this.photos[this.focus];
      if (f && f.tex && f.alpha > 0.004) { const ix = list.indexOf(f); if (ix >= 0) { list.splice(ix, 1); list.push(f); } }
      gl.useProgram(PH.p);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      PH.m4('projectionMatrix', this.proj);
      PH.m4('modelViewMatrix', this.view);
      PH.v3('u_camRight', b.r); PH.v3('u_camUp', b.u);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.photoQuad);
      gl.enableVertexAttribArray(PH.A.aCorner);
      gl.vertexAttribPointer(PH.A.aCorner, 2, gl.FLOAT, false, 0, 0);
      gl.activeTexture(gl.TEXTURE0);
      gl.uniform1i(PH.U.u_tex, 0);
      for (const p of list) {
        gl.bindTexture(gl.TEXTURE_2D, p.tex);
        PH.v3('u_center', p.center);
        PH.v2('u_size', p.size[0], p.size[1]);
        PH.v4('u_uv', p.uv);
        const rw = Math.min(p.size[0], p.size[1]) * 0.085;
        PH.v2('u_round', rw / p.size[0], rw / p.size[1]);
        PH.u('u_alpha', clamp(p.alpha * p.shade, 0, 1));
        PH.u('u_focus', this.focus === p.i ? 1 : 0);
        PH.u('u_exposure', this.focus === p.i ? 1.0 + 0.12 * this.focusMix : 0.86);                      // 星河里不能挂"刺眼的白方块"
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        this._tick('photo');
      }
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE);              // 还给粒子
    }
    /* 屏幕点 → 哪张照片：billboard 在屏幕上就是轴对齐矩形。
       nx/ny 用页面坐标（ny 从顶部量），与 sy 同一套口径。 */
    pickPhoto(nx, ny) {
      const W = this.cssW || 1, H = this.cssH || 1;
      if (!this.basis || this.photoGate < 0.12) return -1;
      let best = -1, bestW = Infinity;
      for (let i = 0; i < this.photos.length; i++) {
        const p = this.photos[i];
        if (!p.tex || p.alpha < 0.12) continue;                  // 没纹理 = 屏幕上根本没有它
        const r = this._rectOf(p);
        if (!r) continue;
        const k = (i === this.focus && this.focusMix > 0.5) ? 1.15 : 1;   // 放大中给一点容差
        if (Math.abs(nx * W - r.sx) <= r.hw * k && Math.abs(ny * H - r.sy) <= r.hh * k && r.depth < bestW) {
          bestW = r.depth; best = i;                             // 重叠时取更近的
        }
      }
      return best;
    }
    _project(pt) {
      const v = this.view, q = this.proj;
      const x = pt[0], y = pt[1], z = pt[2];
      const vx = v[0] * x + v[4] * y + v[8] * z + v[12];
      const vy = v[1] * x + v[5] * y + v[9] * z + v[13];
      const vz = v[2] * x + v[6] * y + v[10] * z + v[14];
      const vw = v[3] * x + v[7] * y + v[11] * z + v[15];
      const cx = q[0] * vx + q[4] * vy + q[8] * vz + q[12] * vw;
      const cy = q[1] * vx + q[5] * vy + q[9] * vz + q[13] * vw;
      const cw = q[3] * vx + q[7] * vy + q[11] * vz + q[15] * vw;
      if (!(cw > 0.2)) return null;
      return { sx: (cx / cw * 0.5 + 0.5) * (this.cssW || 1), sy: (1 - (cy / cw * 0.5 + 0.5)) * (this.cssH || 1), w: cw };
    }

    setScatter(v) { this.scatter = clamp(typeof v === 'number' ? v : 0, 0, 1); }
    setTextAmount(v) { this.textAmount = clamp(typeof v === 'number' ? v : 0, 0, 1); }
    setTextTwist(v) { this.textTwist = typeof v === 'number' ? v : 0; }
    setWord2D(v) { this.textWord = clamp(typeof v === 'number' ? v : 0, 0, 1); }   // [v2.20] 矢量字面层接管量

    /* 逐步错误探针：只有 opts.debug 为真时才付这点开销 */
    _tick(step) {
      if (!this.debug) return;
      const e = this.gl.getError();
      if (e) this.trace.push(step + ':' + e);
    }

    /* ---------- 每帧 ---------- */
    frame(dtMs) {
      const gl = this.gl;
      if (!gl || this.errors.length) return false;
      /* dtMs=0 是合法值（同一帧第二回调），不能被 || 吞成 16ms——那等于每帧白送一次自转；
         负数（回前台首帧时间戳倒挂）也只当 0，否则 elapsed 倒退、targetYaw 暴跳。 */
      const ms = Math.max(0, Number.isFinite(dtMs) ? dtMs : 16);
      const dt = Math.min(0.05, ms / 1000);
      this.elapsed += dt;
      const t = this.elapsed;

      /* fps 统计 */
      this._sampleFrame(ms);

      /* 自转：只要还有活跃指针就不转，松手立即恢复（源项目 :984-986 的 !dragging.size） */
      /* 自转是匀速累加，用真实时间（sdt），掉帧时不该跟着 dt 的夹取一起变慢；
         追赶量另外用被夹过的 dt，这样卡顿不会变成"跳一大格"。 */
      const sdt = Math.min(0.25, ms / 1000);
      if (this.autoSpin && !this.dragging) this.targetYaw += sdt * this.autoSpin;
      this._advanceTheme(sdt);
      const ice = this.themeMix;
      // 流光从树底起步，接近树顶时点亮轮廓，余下时间留给星尘消散。
      if (this.intro < 1) this.flowTime = 0;
      else if (this.treeVisible && !this.scatter) this.flowTime = (this.flowTime + sdt) % HALF_CYCLE;
      const sec = this.flowTime, run = clamp(sec / 6.65, 0, 1);
      const flow = [
        .5 - .5 * Math.cos(Math.PI * run),
        smooth(sec / .65) * (1 - smooth((sec - 5.95) / .85)),
        sec - 5.94
      ];
      /* 阻尼：开场生长期（intro<0.9）手感更绵、成形后收紧到几乎跟手（:989-992） */
      const camDamp = 1 - Math.exp(-dt * (this.intro < 0.9 ? ORBIT.dampSoft : ORBIT.dampFirm));
      /* 一条公式做完两件事：每帧步长封顶（rateMax·dt），再把欠账封顶（拉 target，
         它不进画面所以不会突跳）。2D 降级路径里的 chase2D 是同一套数学。 */
      const chase = (cur, tgt, lagMax, rateMax) => {
        let d = (tgt - cur) * camDamp;
        const cap = rateMax * dt;
        if (d > cap) d = cap; else if (d < -cap) d = -cap;
        cur += d;
        return [cur, clamp(tgt, cur - lagMax, cur + lagMax)];
      };
      [this.yaw, this.targetYaw] = chase(this.yaw, this.targetYaw, ORBIT.lagYaw, ORBIT.rateYaw);
      [this.pitch, this.targetPitch] = chase(this.pitch, this.targetPitch, ORBIT.lagPitch, ORBIT.ratePitch);
      [this.distance, this.targetDistance] = chase(this.distance, this.targetDistance, ORBIT.lagDist, ORBIT.rateDist);
      if (this.pulseStrength) { this.pulseAge += dt; if (this.pulseAge > 3.2) this.pulseStrength = 0; }

      // 粒子到顶后触发一次爆闪，等树顶形状完全显现再开始轻颤。
      const prevIntro = this._prevIntro == null ? this.intro : this._prevIntro;
      if (this.intro < 0.5) { this.starBurstDone = false; this.starShakeStart = null; }
      if (!this.starBurstDone && prevIntro < 0.805 && this.intro >= 0.805) {
        this.starBurstDone = true;
        this.crownBurst();
      }
      if (this.starShakeStart == null && this.intro >= 0.965) this.starShakeStart = t;
      this._prevIntro = this.intro;
      if (this.burstAlive) this._updateBurst(dt);

      /* 相机 */
      const cp = Math.cos(this.pitch), sp = Math.sin(this.pitch);
      const camYaw = this.yaw + this.introYaw;           // [开场] 相机绕树转，树本体与 pose 都不动
      const cy = Math.cos(camYaw), sy = Math.sin(camYaw);
      const dv = this.dollyVec();                     // [v2.4] 分栏：整个机位左右横移
      const vd = this.viewDistance();
      const ex = vd * cp * cy + dv[0], ey = this.targetY + vd * sp + dv[1], ez = vd * cp * sy + dv[2];
      const aspect = this.renderW / this.renderH;
      perspective(this.proj, (FOV * Math.PI) / 180, aspect, 0.1, 180);
      lookAt(this.view, ex, ey, ez, 0 + dv[0], this.targetY + dv[1], 0 + dv[2]);

      /* [v2.1] 照片层：先取相机基向量（billboard 与命中都要用），再推状态、摆位置 */
      this.basis = this.cameraBasis();
      const photosActive = this.photoGate > .001 || this.photoGateWant > 0 || this.focusMix > .001;
      if (photosActive || performance.now() >= this.nextPhotoCheck) this.updatePhotos(dt);
      this.streamPhotos(!this.scatter || (!photosActive && this.scatter === 1));
      if (this.photoGate > .06) this.shadePhotos();
      if (photosActive) for (const q of this.photos) {
        let tx0 = q.base[0], ty0 = q.base[1], tz0 = q.base[2];
        if (this.focus === q.i) {                       // 放大：拉到相机正前方 dd 处
          const dd = Math.max(4.2, this.viewDistance() - 9.5), b = this.basis;
          /* 横屏时照片收到右半屏：偏移按"该深度上的半屏宽"算，拉近拉远画面位置都不漂 */
          const px = this.photoPan * this.worldHalfW(dd);
          const py = this.photoPanY * this.worldHalfH(dd);   // [v2.6] 同一个道理，往上是 u 轴
          tx0 = b.eye[0] + b.f[0] * dd + b.r[0] * px + b.u[0] * py;
          ty0 = b.eye[1] + b.f[1] * dd + b.r[1] * px + b.u[1] * py;
          tz0 = b.eye[2] + b.f[2] * dd + b.r[2] * px + b.u[2] * py;
        }
        const kk = Math.min(1, dt * (this.focus === q.i ? 7.5 : 5.5));
        q.center[0] += (tx0 - q.center[0]) * kk;
        q.center[1] += (ty0 - q.center[1]) * kk;
        q.center[2] += (tz0 - q.center[2]) * kk;
      }
      /* 1. 主场景 → mainTarget */
      gl.bindFramebuffer(gl.FRAMEBUFFER, this.main.fb);
      gl.viewport(0, 0, this.renderW, this.renderH);
      gl.clearColor(0, 0, 0, 1);
      gl.clear(gl.COLOR_BUFFER_BIT);
      this._drawPhotos(gl);                            // [v2.1] 先照片，后粒子

      const P = this.pTree;
      gl.useProgram(P.p);
      P.m4('projectionMatrix', this.proj);
      P.m4('modelViewMatrix', this.view);
      P.v3('u_flow', flow); P.u('u_time', t);
      P.u('u_pixelScale', this.pixelScale);
      P.u('u_sizeBoost', QUALITY[this.quality].sizeBoost);
      P.u('u_densityNormalizer', this.parts.densityNormalizer * this.gain);
      P.u('u_scatter', this.scatter || 0);   // [v2.1] 0 = 纯树形，1 = 整片星云
      /* [v2.1] 文字缓冲只在内容变化时上传（一次拖树文字最多 3MB，别每帧来一遍）。
         bufferSubData 改的是同一块 STATIC_DRAW 显存，容量不变所以安全。 */
      if (this._textDirty && this.pBuf) {
        const gl2 = this.gl;
        gl2.bindBuffer(gl2.ARRAY_BUFFER, this.pBuf.aTextPos);
        gl2.bufferSubData(gl2.ARRAY_BUFFER, 0, this.parts.text);
        gl2.bindBuffer(gl2.ARRAY_BUFFER, this.pBuf.aTextSel);
        gl2.bufferSubData(gl2.ARRAY_BUFFER, 0, this.parts.sel);
        this._textDirty = false;
      }
      P.u('u_textAmount', this.textAmount || 0);
      P.v3('u_textCenter', this.textAnchor());        // [v2.4] 分栏时机位横移后的文字锚点
      P.u('u_textScale', this.textScale);             // [v2.5] 手机分栏时整块字等比缩小
      P.u('u_textTwist', this.textTwist || 0);
      P.u('u_textWord', this.textWord || 0);          // [v2.20] 矢量字面层接管 → 粒子字退场
      P.u('u_scatterTwist', 1.35);
      P.v3('u_iceBlue', ICE_BLUE);
      P.v3('u_blush', BLUSH);
      P.u('u_ice', ice); P.u('u_intro', this.intro);
      P.u('u_countdown', -1);
      P.u('u_countdownRestore', 0);
      P.i('u_treeVisible', this.treeVisible ? 1 : 0);
      P.i('u_mobile', this.mobile ? 1 : 0);
      P.i('u_floorVisible', this.floorVisible ? 1 : 0);
      P.i('u_digits', 0);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, this._dummyTex);
      P.v3('u_skyAtmo', THEME.skyGlow);
      P.v3('u_starCore', iceColor(THEME.starCore, ICE_CORE, ice));
      for (let i = 0; i < 5; i++) P.v3('u_palette[' + i + ']', THEME.palette[i]);
      P.v3('u_pulseOrigin', this.pulseOrigin || [0, 4.6, 0]);
      P.u('u_pulseAge', this.pulseAge == null ? 10 : this.pulseAge);
      P.u('u_pulseStrength', this.pulseStrength || 0);
      P.u('u_maxPoint', this.maxPoint);
      P.u('u_floorGain', this.floorGain);
      this._bindAttrib(P, ATTRS.map(([attr, , n]) => [attr, this.pBuf[attr], n]));
      this._tick('tree');
    gl.drawArrays(gl.POINTS, 0, this.parts.count);

      /* 2. 开场仅绘制树身粒子，成树后恢复原有的流光网格。 */
      const sc = this.scatter;
      if (this.intro === 1 && this.treeVisible && sc < .48) {
        const R = this.pRib;
        gl.useProgram(R.p);
        R.m4('projectionMatrix', this.proj);
        R.m4('modelViewMatrix', this.view);
        R.v3('u_flow', flow); R.u('u_time', t); R.u('u_scatter', sc); R.u('u_intro', this.intro);
        R.v3('u_ribbonColor', iceColor(THEME.ribbonColor, BLUSH, ice));
        this._bindAttrib(R, [['position', this.ribBuf.position, 3], ['aEdge', this.ribBuf.edge, 1], ['aProgress', this.ribBuf.progress, 1]]);
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.ribIdx);
        this._tick('ribbon');
        gl.drawElements(gl.TRIANGLES, this.ribN, gl.UNSIGNED_SHORT, 0);
      }

      /* 3. 树顶五角星 */
      /* [v2.7.2] 星随 scatter 参与散/聚（替代 v2.7.1 的 0.02 硬切，收回成树时不再乍现）：
         SDF 星把 intro 乘上包络拉过渐显阈值，粒子星在顶点着色器里按同一条包络缩点、沿 morph 收向中心。
         scatter ≥ 0.55 后整组不可见，直接跳过绘制。 */
      const starEnv = 1 - smooth((sc - 0.02) / 0.53);
      const starShown = this.treeVisible && sc < 0.55;
      // 形变集中在换色中间约 2.5 秒，星芒随粒子散开而淡出。
      const progress = clamp((ice - .15) / .70, 0, 1);
      const starAlpha = 1 - smooth((progress - .025) / .30);
      // Only the five-pointed star has a solid glow pass.
      if (starShown && starAlpha > 0) {
        const S = this.pStar;
        gl.useProgram(S.p);
        S.m4('projectionMatrix', this.proj);
        S.m4('modelViewMatrix', this.view);
        S.u('u_time', t); S.u('u_pixelScale', this.pixelScale); S.u('u_scatter', sc);
        S.u('u_intro', this.intro * starEnv); S.u('u_countdownVisibility', 1);
        S.u('u_starMax', Math.min(224, this.maxPoint));
        S.i('u_depthOnly', 0);
        this._bindAttrib(S, [['position', this.starBuf, 3]]);
        S.u('u_opacity', starAlpha);
        S.v3('u_starBody', THEME.starBody); S.v3('u_starCore', THEME.starCore);
        gl.drawArrays(gl.POINTS, 0, 1);
      }
      this._tick('star');

      /* 3b. 星体点云（v2.7：星"用粒子来做"，与 SDF 星同机位、同显隐；u_scatter 透传真实值参与散/聚） */
      if (starShown) {
        const SP = this.pStarP, bb = this.basis || this.cameraBasis();
        gl.useProgram(SP.p);
        SP.m4('projectionMatrix', this.proj);
        SP.m4('modelViewMatrix', this.view);
        SP.v3('u_flow', flow); SP.u('u_time', t); SP.u('u_pixelScale', this.pixelScale);
        SP.u('u_intro', this.intro); SP.u('u_scatter', sc);
        SP.u('u_shakeAge', this.starShakeStart == null ? -1 : (t - this.starShakeStart));
        SP.v3('u_crown', [0, 9.93, 0]);
        SP.v3('u_camR', bb.r); SP.v3('u_camU', bb.u);
        SP.u('u_progress', progress);
        SP.v3('u_starBody', THEME.starBody); SP.v3('u_starCore', THEME.starCore);
        SP.v3('u_iceBlue', ICE_BLUE); SP.v3('u_blush', BLUSH);
        const buf = this.starPBuf;
        this._bindAttrib(SP, [['aStar', buf.aStar, 2], ['aHeart', buf.aHeart, 3],
                              ['aPhase', buf.aPhase, 1], ['aSize', buf.aSize, 1]]);
        SP.i('u_echo', 0);
        gl.drawArrays(gl.POINTS, 0, this.starPN);
        // 复用轮廓粒子，三个实例分别绘制亮点和两段渐淡的拖尾。
        if (flow[2] > 0 && flow[2] < 2.56 && sc < .1) {
          SP.i('u_echo', 1);
          gl.drawArraysInstanced(gl.POINTS, 0, ice > .5 ? 200 : this.starPN, 3);
        }
        this._tick('starp');
      }

      /* 3c. 树顶星爆发火花（v2.7；只在树形态里画，炸字瞬间就收） */
      if (this.treeVisible && sc < 0.02 && (this.burstAlive || this._burstDirty)) {
        this._uploadBurst();
        const BP = this.pBurst;
        gl.useProgram(BP.p);
        BP.m4('projectionMatrix', this.proj);
        BP.m4('modelViewMatrix', this.view);
        BP.u('u_pixelScale', this.pixelScale);
        this._bindAttrib(BP, [['position', this.burstBuf.position, 3], ['aColor', this.burstBuf.aColor, 3],
          ['aSize', this.burstBuf.aSize, 1], ['aLife', this.burstBuf.aLife, 1]]);
        gl.drawArrays(gl.POINTS, 0, this.burstMax);
        this._tick('burst');
      }

      /* 4. 轻柔细雪 */
      const W = this.pSnow;
      gl.useProgram(W.p);
      W.m4('projectionMatrix', this.proj);
      W.m4('modelViewMatrix', this.view);
      W.u('u_time', t); W.u('u_pixelScale', this.pixelScale); W.u('u_intro', this.intro);
      W.v3('u_iceBlue', ICE_BLUE);
      W.v3('u_blush', BLUSH);
      W.u('u_ice', ice); W.u('u_scatter', 0);
      W.u('u_maxPoint', this.maxPoint);
      this._bindAttrib(W, [['position', this.snowBuf.position, 3], ['aSize', this.snowBuf.size, 1],
        ['aPhase', this.snowBuf.phase, 1], ['aSpeed', this.snowBuf.speed, 1], ['aSpin', this.snowBuf.spin, 1]]);
      this._tick('bigsnow');
    gl.drawArrays(gl.POINTS, 0, this.snowN);

      /* 5. bloom：提取 → 横向模糊 → 纵向模糊（都是 1/4 分辨率） */
      gl.bindFramebuffer(gl.FRAMEBUFFER, this.bA.fb);
      gl.viewport(0, 0, this.bA.w, this.bA.h);
      gl.clearColor(0, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT);
      gl.useProgram(this.pExtract.p);
      this.pExtract.i('u_scene', 0);
      this.pExtract.u('u_threshold', 0.56);
      gl.bindTexture(gl.TEXTURE_2D, this.main.tex);
      this._drawQuad(this.pExtract);

this._tick('extract');
            gl.bindFramebuffer(gl.FRAMEBUFFER, this.bB.fb);
      gl.viewport(0, 0, this.bB.w, this.bB.h);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.useProgram(this.pBlur.p);
      this.pBlur.i('u_tex', 0);
      gl.bindTexture(gl.TEXTURE_2D, this.bA.tex);
      this.pBlur.v2('u_step', 1 / this.bA.w, 0);
      this._drawQuad(this.pBlur);

this._tick('blurH');
            gl.bindFramebuffer(gl.FRAMEBUFFER, this.bA.fb);
      gl.viewport(0, 0, this.bA.w, this.bA.h);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.useProgram(this.pBlur.p);
      gl.bindTexture(gl.TEXTURE_2D, this.bB.tex);
      this.pBlur.v2('u_step', 0, 1 / this.bB.h);
      this._drawQuad(this.pBlur);

      /* 6. 合成到屏幕：bloom + 曝光 + 天空底 + 地面薄雾 + 暗角 + 抖动 */
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.viewport(0, 0, this.renderW, this.renderH);
      gl.disable(gl.BLEND);
      gl.useProgram(this.pComp.p);
      this.pComp.i('u_scene', 0); this.pComp.i('u_bloom', 1);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, this.main.tex);
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, this.bA.tex);
      this.pComp.u('u_bloomStrength', this.bloomStrength);
      this.pComp.u('u_exposure', this.exposure);
      this.pComp.u('u_aspect', aspect);
      this.pComp.u('u_time', t);
      this.pComp.v3('u_skyBase', THEME.skyBase);
      this.pComp.v3('u_skyGlow', THEME.skyGlow);
      this.pComp.v3('u_floorHaze', THEME.floorHaze);
this._tick('blurV');
            this.pComp.u('u_dark', this._dark == null ? 1 : this._dark);
      this._tick('composite');
      this._drawQuad(this.pComp);
      this._tick('screen');
      gl.enable(gl.BLEND);
      return true;
    }

    /* 淡出整块 GL 画面（滚动/拼字幕退让用），1 = 全显示 */
    setSceneDark(k) { this._dark = clamp(k, 0, 1); }

    _bindAttrib(P, list) {
      const gl = this.gl;
      for (const [name, buf, n] of list) {
        const loc = P.A[name];
        if (loc == null || loc < 0) continue;
        if (!buf) {   // 绑不到 buffer 就等于画一屏黑，还会污染整帧的 GL 错误状态
          this.errors.push('attr ' + name + ': 没有 buffer');
          if (global.console) console.error('[tree-gl] attribute ' + name + ' 没有绑定 buffer');
          gl.disableVertexAttribArray(loc);
          continue;
        }
        gl.bindBuffer(gl.ARRAY_BUFFER, buf);
        gl.enableVertexAttribArray(loc);
        gl.vertexAttribPointer(loc, n, gl.FLOAT, false, 0, 0);
      }
    }
    _drawQuad(P) {
      const gl = this.gl;
      const loc = P.A.aPos;
      gl.bindBuffer(gl.ARRAY_BUFFER, this.quadBuf);
      if (loc != null && loc >= 0) { gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0); }
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    }

    dispose() {
      const gl = this.gl; if (!gl) return;
      for (const p of this.photos) {
        p.cancelLoad?.();
        if (p.tex) gl.deleteTexture(p.tex);
      }
      [this.main, this.bA, this.bB].forEach(t => this._delTarget(t));
      this.gl = null;
    }
  }

  /* 可用性探测：给 index.html 决定要不要走 WebGL 版 */
  GalaxyTree.supported = function () {
    try {
      const c = document.createElement('canvas');
      return !!(global.WebGL2RenderingContext && c.getContext('webgl2'));
    } catch (e) { return false; }
  };

  global.XmasGalaxyTree = function (canvas, opts) {
    const t = new GalaxyTree(canvas, opts);
    return {
      ok: t.gl != null && t.errors.length === 0,
      errors: t.errors,
      impl: t,
      resetIntro: () => t.resetIntro(),
      setIntro: (p) => t.setIntro(p),
      setIntroYaw: (rad) => t.setIntroYaw(rad),
      setVisible: (v) => t.setVisible(v),
      setFloorVisible: (v) => t.setFloorVisible(v),
      setSceneDark: (k) => t.setSceneDark(k),
      setSpin: (v) => t.setSpin(v),
      pulse: (nx, ny) => t.pulse(nx, ny),
      pick: (nx, ny) => t.pick(nx, ny),
      nudge: (dx, dy, touch, rotated) => t.nudge(dx, dy, touch, rotated),
      zoomBy: (d, kind) => t.zoomBy(d, kind),
      setDragging: (n) => t.setDragging(n),
      orbitOff: () => t.orbitOff(),
      setText: (lines, opt) => t.setText(lines, opt),
      setMorphTargets: (pts, budget) => t.setMorphTargets(pts, budget),
      setScatter: (v) => t.setScatter(v),
      setTextAmount: (v) => t.setTextAmount(v),
      setTextTwist: (v) => t.setTextTwist(v),
      setWord2D: (v) => t.setWord2D(v),
      get textInfo() { return t.textInfo; },
      get textExtent() { return t.textExtent; },
      focusRect() {                                     /* [v2.5] 放大那张此刻在屏幕上的真实框（飞行途中也在动）：
         #sky 的高清层照着它画，两层就永远压在同一块地方，交接时看不见"两张图" */
        const i = t.focus; if (i < 0 || !t.photos[i]) return null;
        const r = t._rectOf(t.photos[i]); if (!r) return null;
        return { x: r.sx, y: r.sy, w: r.hw * 2, h: r.hh * 2 };
      },
      screenOfText(scale) {                             /* [v2.5] 分栏取证：字块投到屏幕上的方框（css px）。
         [v2.18] 改真投影，和顶点着色器走同一条变换：字面局部点 (lx,ly) 先乘 u_textScale、
         经 transpose(mat3(view)) 转到世界（着色器就是这么摆字的），再乘 view·proj 落到 ndc。
         旧版拿欧氏距离当深度——文本离轴时视深 z<dd，比例整体偏小、越靠边越歪，矢量字面层
         照着它画就会缩水错位。textAmount=1 时 twist=0，字面正对相机，四角即精确外框。 */
        const e = t.textExtent, V = t.view, M = t.proj;
        if (!e || !V || !M) return null;
        const k = (typeof scale === 'number' ? scale : t.textScale);
        const a = t.textAnchor(), cw = t.cssW || 0, ch = t.cssH || 0;
        const tw = (lx, ly) => {
          const x = a[0] + (V[0] * lx + V[1] * ly) * k;          // transpose(mat3(V)) * local：
          const y = a[1] + (V[4] * lx + V[5] * ly) * k;          // 局部 x 对右轴 (V0,V4,V8)、
          const z = a[2] + (V[8] * lx + V[9] * ly) * k;          // 局部 y 对上轴 (V1,V5,V9)
          const vx = V[0] * x + V[4] * y + V[8] * z + V[12];
          const vy = V[1] * x + V[5] * y + V[9] * z + V[13];
          const vz = V[2] * x + V[6] * y + V[10] * z + V[14];
          const px_ = M[0] * vx + M[4] * vy + M[8] * vz + M[12];
          const py_ = M[1] * vx + M[5] * vy + M[9] * vz + M[13];
          const pw = Math.max(0.1, -vz);                          // 透视矩阵下 clip w = -vz
          return [cw / 2 + (px_ / pw) * cw / 2, ch / 2 - (py_ / pw) * ch / 2, pw];
        };
        const A = tw(e.x0, e.y1), B = tw(e.x1, e.y1), C = tw(e.x0, e.y0), D = tw(e.x1, e.y0);
        const l = Math.round(Math.min(A[0], B[0], C[0], D[0])), r = Math.round(Math.max(A[0], B[0], C[0], D[0]));
        const tp = Math.round(Math.min(A[1], B[1], C[1], D[1])), bt = Math.round(Math.max(A[1], B[1], C[1], D[1]));
        return { l: l, r: r, t: tp, b: bt,
                 cx: Math.round((l + r) / 2), cy: Math.round((tp + bt) / 2),
                 d: +((A[2] + D[2]) / 2).toFixed(1) };
      },
      setPhotos: (list) => t.setPhotos(list),
      /* [轮播] 页面侧要同步 PHOTOS[]/#sky/DOM 墙三份平行列表，所以要能读回每格现在的
         src/onScreen/focus —— 不给这个口子，页面就只能猜，猜错就是"星海里一张、放大是另一张"。 */
      swapPhoto: (i, item) => t.swapPhoto(i, item),
      photoAt: (i) => {
        const p = t.photos[i];
        return p ? { src: p.src, date: p.date, caption: p.caption, onScreen: !!p.onScreen,
                     aspect: p.aspect || 0, hasTex: !!p.tex, pending: p.next?.src || '' } : null;
      },
      photoCount: () => t.photos.length,
      photoOnScreen: (i) => !!(t.photos[i] && t.photos[i].onScreen),
      offScreenSlots: () => t.photos.map((p, i) => [p, i]).filter(([p]) => !p.onScreen).map(([, i]) => i),
      setPhotoGate: (v) => t.setPhotoGate(v),
      setTextPan: (f) => t.setTextPan(f),
      setPhotoPan: (f) => t.setPhotoPan(f),
      setDolly: (f) => t.setDolly(f),
      setTextScale: (f) => t.setTextScale(f),
      setPhotoPanY: (f) => t.setPhotoPanY(f),
      photoAspect: (i) => (t.photos[i] ? (t.photos[i].aspect || t.photoAspect || 0.75) : 0.75),
      setFocusBox: (w, h) => t.setFocusBox(w, h),
      get dolly() { return t.dolly; }, get textScale() { return t.textScale; },
      get textAmount() { return t.textAmount; },   // [v2.18] #sky 字面层按它淡入淡出
      setPhotoBudget: (n) => t.setPhotoBudget(n),
      pickPhoto: (nx, ny) => t.pickPhoto(nx, ny),
      focusPhoto: (i) => t.focusPhoto(i),
      setFocusReady: (ready) => { t.focusReady = ready; },
      setViewport: (w, h) => t.setViewport(w, h),
      get focus() { return t.focus; },
      get focusMix() { return t.focusMix; },
      get photoRects() { return t.photoRects(); },
      get photoState() {
        const loaded = t.photos.filter(p => p.tex);
        return { n: t.photos.length, resident: loaded.length, pending: t.photos.filter(p => p.loading).length,
                 budget: t.photoBudget, onScreen: t.photos.filter(p => p.onScreen).length,
                 loaded: loaded.length, bad: t.photos.filter(p => p.bad).length,
                 res: loaded.map(p => p.i),
                 gate: +t.photoGate.toFixed(3), focus: t.focus, mix: +t.focusMix.toFixed(3) };
      },
      get pose() { return { yaw: t.yaw, pitch: t.pitch, distance: t.distance }; },
      /* 取证用：target 是"意图"，pose 是"画面"。两者差多少 = 阻尼欠了多少账，
         v2.1.1 封顶之后这个差就是被封顶的那个上限，出问题时一眼看得出是谁在吞操作。 */
      get orbitTarget() { return { yaw: t.targetYaw, pitch: t.targetPitch, distance: t.targetDistance }; },
      /* [v2.7] 树顶星取证：intro 走到哪、爆发放没放、振动衰减到多少（shakeAge 单位秒，sx/sy 是树冠星心的 CSS 像素坐标） */
      get star() {
        const b = t.cameraBasis();
        const rel = [-b.eye[0], 9.93 - b.eye[1], -b.eye[2]];
        const z = Math.max(rel[0] * b.f[0] + rel[1] * b.f[1] + rel[2] * b.f[2], 0.1);
        const x = rel[0] * b.r[0] + rel[1] * b.r[1] + rel[2] * b.r[2];
        const y = rel[0] * b.u[0] + rel[1] * b.u[1] + rel[2] * b.u[2];
        const age = t.starShakeStart == null ? -1 : t.elapsed - t.starShakeStart;
        return { intro: t.intro, starPN: t.starPN, burstDone: t.starBurstDone, burstAlive: t.burstAlive,
                 shakeAge: +age.toFixed(3), shakeAmp: +(age < 0 ? 0 : 0.10 * Math.exp(-age * 2.2) + 0.006).toFixed(4),
                 sx: +((t.renderW / 2 + (x / z) * t.pixelScale) * (t.cssW / t.renderW)).toFixed(1),
                 sy: +((t.renderH / 2 - (y / z) * t.pixelScale) * (t.cssH / t.renderH)).toFixed(1) };
      },
      get iceMix() { return t.themeMix; },
      get spin() { return t.autoSpin; },
      get dragging() { return t.dragging; },
      resize: () => t.resize(),
      frame: (dt) => t.frame(dt),
      get fps() { return t.fps; },
      get renderScale() { return t.renderScale; },
      get count() { return t.parts ? t.parts.count : 0; },
      get quality() { return t.quality; },
      setQuality: (q) => t.setQuality(q),
      buildMs: () => t.buildMs || 0,
      dispose: () => t.dispose()
    };
  };
  global.XmasGalaxyTree.supported = GalaxyTree.supported;
  global.XmasGalaxyTree.THEME = THEME;
  global.XmasGalaxyTree.QUALITY = QUALITY;
})(typeof window !== 'undefined' ? window : globalThis);
