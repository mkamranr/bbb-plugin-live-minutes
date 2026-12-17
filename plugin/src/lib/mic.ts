// Microphone tap: 16 kHz mono 16-bit PCM in 100 ms frames.
// The browser's own sample rate is used for the stream (Firefox cannot connect a
// microphone to a context running at another rate) and down-sampled here by
// averaging, which also acts as a simple anti-alias filter.

export const OUT_RATE = 16000;
export const FRAME = 1600; // samples per message = 100 ms

/** Stateful box-filter decimator from `inRate` to 16 kHz producing Int16 frames. */
export class Decimator {
  private ratio: number;

  private acc = 0;

  private sum = 0;

  private cnt = 0;

  private out = new Int16Array(FRAME);

  private n = 0;

  constructor(inRate: number, private emit: (frame: ArrayBuffer) => void) {
    this.ratio = Math.max(1, inRate / OUT_RATE);
  }

  push(samples: Float32Array): void {
    for (let k = 0; k < samples.length; k += 1) {
      this.sum += samples[k];
      this.cnt += 1;
      this.acc += 1;
      if (this.acc >= this.ratio) {
        this.acc -= this.ratio;
        const v = Math.max(-1, Math.min(1, this.sum / this.cnt));
        this.sum = 0;
        this.cnt = 0;
        this.out[this.n] = v < 0 ? v * 0x8000 : v * 0x7fff;
        this.n += 1;
        if (this.n === FRAME) {
          this.emit(this.out.slice().buffer);
          this.n = 0;
        }
      }
    }
  }
}

// The worklet runs the same algorithm; it is kept as a string so the plugin stays one file.
const WORKLET = `
class LiveMinutesTap extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = Math.max(1, sampleRate / ${OUT_RATE});
    this.acc = 0; this.sum = 0; this.cnt = 0; this.n = 0;
    this.out = new Int16Array(${FRAME});
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (let k = 0; k < ch.length; k++) {
      this.sum += ch[k]; this.cnt++; this.acc += 1;
      if (this.acc >= this.ratio) {
        this.acc -= this.ratio;
        const v = Math.max(-1, Math.min(1, this.sum / this.cnt));
        this.sum = 0; this.cnt = 0;
        this.out[this.n++] = v < 0 ? v * 0x8000 : v * 0x7fff;
        if (this.n === ${FRAME}) {
          const buf = this.out.slice().buffer;
          this.port.postMessage(buf, [buf]);
          this.n = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor('live-minutes-tap', LiveMinutesTap);
`;

export class MicTap {
  private stream: MediaStream | null = null;

  private ctx: AudioContext | null = null;

  private nodes: AudioNode[] = [];

  get running(): boolean {
    return this.stream !== null;
  }

  async start(onFrame: (buf: ArrayBuffer) => void): Promise<void> {
    if (this.stream) return;
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1,
      },
    });
    this.stream = stream;
    const ctx = new AudioContext();
    this.ctx = ctx;
    const src = ctx.createMediaStreamSource(stream);
    const mute = ctx.createGain();
    mute.gain.value = 0; // keep the graph pulling without playing the microphone back
    mute.connect(ctx.destination);
    try {
      const url = URL.createObjectURL(new Blob([WORKLET], { type: 'application/javascript' }));
      await ctx.audioWorklet.addModule(url);
      URL.revokeObjectURL(url);
      const node = new AudioWorkletNode(ctx, 'live-minutes-tap');
      node.port.onmessage = (e) => onFrame(e.data as ArrayBuffer);
      src.connect(node);
      node.connect(mute);
      this.nodes = [src, node, mute];
    } catch {
      // No AudioWorklet (old browser or a content policy against blob: modules).
      const dec = new Decimator(ctx.sampleRate, onFrame);
      const proc = ctx.createScriptProcessor(4096, 1, 1);
      proc.onaudioprocess = (e) => dec.push(e.inputBuffer.getChannelData(0));
      src.connect(proc);
      proc.connect(mute);
      this.nodes = [src, proc, mute];
    }
    if (ctx.state === 'suspended') await ctx.resume().catch(() => undefined);
  }

  stop(): void {
    this.nodes.forEach((n) => { try { n.disconnect(); } catch { /* already */ } });
    this.nodes = [];
    if (this.stream) this.stream.getTracks().forEach((tr) => tr.stop());
    this.stream = null;
    if (this.ctx) this.ctx.close().catch(() => undefined);
    this.ctx = null;
  }
}
