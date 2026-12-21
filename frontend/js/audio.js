"use strict";
(() => {
  const button = document.getElementById('music');
  const music = new Audio();
  const config = window.XMAS?.audio;
  const volume = config?.volume ?? 0.5;
  const original = 'assets/audio/changan-v2.mp3';
  const src = config?.src || original;
  let wanted = true;
  let fading = 0;

  function updateButton() {
    const playing = wanted && !music.paused && !music.muted;
    button.classList.toggle('muted', !playing);
    button.setAttribute('aria-label', playing ? '暂停背景音乐' : '播放背景音乐');
  }

  // 被浏览器拦截时保留歌曲开头，下一次有效操作同步调用 play。
  function play() {
    if (!wanted || !music.paused || music.error) return;
    try {
      music.play()?.catch(updateButton);
    } catch {
      updateButton();
    }
  }

  function onGesture(event) {
    if (button.contains(event.target) || navigator.userActivation?.isActive === false) return;
    play();
  }
  for (const name of ['pointerdown','pointerup','touchstart','touchend','mousedown','keydown','click']) {
    document.addEventListener(name, onGesture, { capture:true, passive:true });
  }
  window.addEventListener('pageshow', play);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) play(); });
  function onBridgeReady() {
    play();
    try {
      window.WeixinJSBridge?.invoke('getNetworkType', {}, play);
    } catch { /* 部分内置浏览器不提供此接口 */ }
  }
  document.addEventListener('WeixinJSBridgeReady', onBridgeReady);

  button.addEventListener('click', event => {
    event.stopPropagation();
    clearInterval(fading);
    wanted = !(wanted && !music.paused && !music.muted);
    music.autoplay = wanted;
    if (wanted) {
      music.muted = false;
      music.volume = volume;
      play();
    } else {
      const start = music.volume;
      let step = 0;
      fading = setInterval(() => {
        music.volume = start * (1 - ++step / 12);
        if (step === 12) {
          clearInterval(fading);
          music.pause();
          music.volume = volume;
        }
      }, 40);
    }
    updateButton();
  });

  music.id = 'bgm';
  music.autoplay = true;
  music.loop = true;
  music.preload = 'auto';
  music.volume = volume;
  music.setAttribute('playsinline', '');
  document.body.appendChild(music);
  for (const name of ['playing','pause','error','volumechange']) {
    music.addEventListener(name, updateButton);
  }
  music.addEventListener('canplay', play);
  if (src === original && music.canPlayType('audio/ogg; codecs="opus"') === 'probably') {
    music.addEventListener('error', () => {
      const position = music.currentTime;
      music.src = original;
      if (position > 0) {
        music.addEventListener('loadedmetadata', () => { music.currentTime = position; }, { once:true });
      }
      play();
    }, { once:true });
    music.src = 'assets/audio/changan-v2-112.ogg';
  } else {
    music.src = src;
  }
  play();
  if (window.WeixinJSBridge) onBridgeReady();
})();
