/** Webcam selection: open a camera, remember the choice, cycle with C. */

const STORAGE_KEY = "stage-cam";
const IDEAL = { width: 1920, height: 1080 };

export class Camera {
  private devices: MediaDeviceInfo[] = [];
  private index = -1;

  constructor(private readonly video: HTMLVideoElement) {}

  /** Open the remembered camera, or the default one. Returns its label. */
  async startInitial(): Promise<string> {
    // Labels stay blank until permission is granted, so open one first.
    let label = await this.start(null);
    const wanted = readStorage();
    const hit = wanted && this.devices.find((d) => d.deviceId === wanted);
    if (hit && this.devices[this.index] !== hit) label = await this.start(hit.deviceId);
    return label;
  }

  /** Switch to the next camera. Returns its label, or null if there is only one. */
  async cycle(): Promise<string | null> {
    if (this.devices.length < 2) return null;
    const next = this.devices[(this.index + 1) % this.devices.length];
    const label = await this.start(next.deviceId);
    writeStorage(next.deviceId);
    return label;
  }

  stop(): void {
    const stream = this.video.srcObject as MediaStream | null;
    stream?.getTracks().forEach((t) => t.stop());
    this.video.srcObject = null;
  }

  private async start(deviceId: string | null): Promise<string> {
    this.stop();
    const constraints = (id: string | null): MediaStreamConstraints => ({
      audio: false,
      video: {
        width: { ideal: IDEAL.width },
        height: { ideal: IDEAL.height },
        ...(id ? { deviceId: { exact: id } } : {}),
      },
    });

    let stream: MediaStream | null = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia(constraints(deviceId));
    } catch (err) {
      // One dead camera must not kill the stage: try every other one.
      const all = (await navigator.mediaDevices.enumerateDevices()).filter(
        (d) => d.kind === "videoinput",
      );
      for (const d of all) {
        try {
          stream = await navigator.mediaDevices.getUserMedia(constraints(d.deviceId));
          break;
        } catch {
          // try the next one
        }
      }
      if (!stream) throw err;
    }

    this.video.srcObject = stream;
    await new Promise<void>((resolve) => {
      if (this.video.readyState >= 1) resolve();
      else this.video.onloadedmetadata = () => resolve();
    });
    await this.video.play().catch(() => {});

    this.devices = (await navigator.mediaDevices.enumerateDevices()).filter(
      (d) => d.kind === "videoinput",
    );
    const track = stream.getVideoTracks()[0];
    this.index = this.devices.findIndex((d) => d.label === track.label);
    return track.label || "default";
  }
}

function readStorage(): string {
  try {
    return localStorage.getItem(STORAGE_KEY) ?? "";
  } catch {
    return "";
  }
}

function writeStorage(value: string): void {
  try {
    localStorage.setItem(STORAGE_KEY, value);
  } catch {
    // private mode etc.: the choice just isn't remembered
  }
}
