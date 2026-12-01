"""Sony CSL (Component Sound Library) HD/SQ/BD parsing and software synthesis.

The game's music is *not* streamed audio: every track is three files (the
``A040``-``A220`` triplets), in Sony's CSL formats:

* ``.hd`` (Head) - the instrument bank: ``Prog`` programs, ``Sset`` key/velocity
  maps, ``Smpl`` sample parameters and ``Vagi`` VAG descriptors.
* ``.sq`` (Sequ) - a Sony-MIDI sequence: one or more ``Midi`` blocks of
  ``[varlen delta] status data`` events (with the Sony tweaks below).
* ``.bd`` (Body)  - the PS2 SPU2 ADPCM sample data (16-byte frames of 28
  samples, 1 header + 1 flag byte + 14 data bytes).

This module parses all three, decodes the ADPCM, resolves each note through
program -> split -> sample set -> sample -> VAG and mixes the result to 44.1 kHz
stereo.  It is a "soundfont"-style renderer: it does not emulate the SPU2 ADSR
or LFO exactly, but every sample, pitch, velocity, pan and loop is the game's.

Sequence encoding notes (see ``docs/bgm.md``):

* note-off (``8n``) has no velocity byte;
* a data byte with bit 7 set is masked to 7 bits and means the *next* event has
  no delta byte;
* running status, ``FF 51`` tempo and ``FF 2F`` end;
* loops are NRPN: ``CC99=0, CC6=id`` marks a start and
  ``CC99=1, CC6=id, CC38=n`` jumps back (``n=0`` loops forever).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

F0 = (0, 60, 115, 98, 122)
F1 = (0, 0, -52, -55, -60)

# VAG frame flag byte (second byte of each 16-byte frame).
FLAG_LOOP_END = 0x01
FLAG_LOOP = 0x02
FLAG_LOOP_START = 0x04
FLAG_END = 0x07


# ---------------------------------------------------------------------------
# chunk helpers
# ---------------------------------------------------------------------------
def read_chunks(data: bytes) -> dict[bytes, bytes]:
    """Split an IECS file into ``{chunk type: payload}`` (types byte-reversed)."""
    out: dict[bytes, bytes] = {}
    pos = 0
    while pos + 12 <= len(data) and data[pos:pos + 4] == b"IECS":
        ctype = data[pos + 4:pos + 8]
        size = struct.unpack_from("<I", data, pos + 8)[0]
        if size < 12 or pos + size > len(data):
            break
        out[ctype] = data[pos + 12:pos + size]
        pos += size
    return out


def _table(payload: bytes, record: int) -> list[bytes]:
    """Return the records of an offset-table chunk.

    The leading u32 is the *maximum index* (so there are ``count + 1`` records)
    and each u32 offset after it is relative to the start of the chunk.
    """
    if len(payload) < 4:
        return []
    max_index = struct.unpack_from("<I", payload, 0)[0]
    count = max_index + 1
    offsets = [struct.unpack_from("<I", payload, 4 + 4 * i)[0] for i in range(count)]
    records = []
    for i, off in enumerate(offsets):
        start = off - 12  # offsets count from the chunk header
        end = (offsets[i + 1] - 12) if i + 1 < count else len(payload)
        records.append(payload[start:end])
    return records


# ---------------------------------------------------------------------------
# HD (instrument bank)
# ---------------------------------------------------------------------------
@dataclass
class Vag:
    offset: int
    end: int
    rate: int
    loop: bool


@dataclass
class Sample:
    vag: int
    base: int
    pan: int
    volume: int
    adsr1: int
    adsr2: int


@dataclass
class Split:
    sset: int
    key_low: int


@dataclass
class Program:
    volume: int
    pan: int
    splits: list[Split] = field(default_factory=list)
    # True when the program's splits use one-shot (percussive) samples.
    percussive: bool = False


@dataclass
class Bank:
    vags: list[Vag]
    samples: list[Sample]
    sample_sets: list[list[int]]
    programs: list[Program]

    def resolve(self, program: int, note: int) -> Sample | None:
        """Pick the sample for ``note`` under ``program`` (highest key_low <= note)."""
        if not self.programs:
            return None
        prog = self.programs[max(0, min(program, len(self.programs) - 1))]
        if not prog.splits:
            return None
        split = None
        for sp in prog.splits:
            if sp.key_low <= note and (split is None or sp.key_low > split.key_low):
                split = sp
        if split is None:
            split = min(prog.splits, key=lambda s: s.key_low)
        if split.sset >= len(self.sample_sets):
            return None
        ids = self.sample_sets[split.sset]
        if not ids or ids[0] >= len(self.samples):
            return None
        return self.samples[ids[0]]


def parse_hd(data: bytes) -> Bank:
    chunks = read_chunks(data)
    if b"igaV" not in chunks:
        raise ValueError("not a CSL HD file (no Vagi chunk)")

    vags: list[Vag] = []
    for rec in _table(chunks[b"igaV"], 8):
        if len(rec) < 8:
            continue
        offset, rate, loop, _ = struct.unpack_from("<IHBB", rec, 0)
        vags.append(Vag(offset=offset, end=0, rate=rate or 44100, loop=bool(loop)))
    for i, vag in enumerate(vags):
        vag.end = vags[i + 1].offset if i + 1 < len(vags) else None  # type: ignore[assignment]

    samples = []
    for rec in _table(chunks.get(b"lpmS", b""), 42):
        if len(rec) < 42:
            continue
        samples.append(
            Sample(
                vag=struct.unpack_from("<H", rec, 0)[0],
                base=rec[0x0B],
                pan=rec[0x0D],
                volume=rec[0x10],
                adsr1=struct.unpack_from("<H", rec, 0x12)[0],
                adsr2=struct.unpack_from("<H", rec, 0x14)[0],
            )
        )

    sample_sets: list[list[int]] = []
    for rec in _table(chunks.get(b"tesS", b""), 0):
        if len(rec) < 4:
            continue
        count = rec[3]
        sample_sets.append(list(struct.unpack_from("<%dH" % count, rec, 4)) if count else [])

    programs: list[Program] = []
    for rec in _table(chunks.get(b"gorP", b""), 0):
        if len(rec) < 8:
            continue
        split_offset = struct.unpack_from("<I", rec, 0)[0]
        nsplit = rec[4]
        split_size = rec[5]
        prog = Program(volume=rec[6], pan=rec[7])
        for k in range(nsplit):
            sp = rec[split_offset + k * split_size:split_offset + (k + 1) * split_size]
            if len(sp) >= 3:
                prog.splits.append(Split(sset=struct.unpack_from("<H", sp, 0)[0], key_low=sp[2]))
        programs.append(prog)

    # A program whose splits resolve to one-shot samples is percussion; it is
    # transient, so a flat sample gain leaves it buried under sustained parts.
    for prog in programs:
        for split in prog.splits:
            if split.sset >= len(sample_sets) or not sample_sets[split.sset]:
                continue
            idx = sample_sets[split.sset][0]
            if idx < len(samples) and samples[idx].vag < len(vags) and not vags[samples[idx].vag].loop:
                prog.percussive = True
                break

    return Bank(vags=vags, samples=samples, sample_sets=sample_sets, programs=programs)


# ---------------------------------------------------------------------------
# VAG ADPCM
# ---------------------------------------------------------------------------
def decode_vag(data: bytes) -> tuple[np.ndarray, np.ndarray]:
    """Decode SPU2 ADPCM to float32 PCM and return ``(pcm, frame flags)``."""
    nframes = len(data) // 16
    if nframes == 0:
        return np.zeros(0, dtype=np.float32), np.zeros(0, dtype=np.uint8)
    frames = np.frombuffer(data[: nframes * 16], dtype=np.uint8).reshape(nframes, 16).astype(np.int32)
    header = frames[:, 0]
    flags = frames[:, 1].astype(np.uint8)
    shift = header & 0x0F
    filt = (header >> 4) & 0x0F
    filt[filt > 4] = 0

    data_bytes = frames[:, 2:16]
    nib = np.empty((nframes, 28), dtype=np.int32)
    nib[:, 0::2] = data_bytes & 0x0F
    nib[:, 1::2] = (data_bytes >> 4) & 0x0F
    nib = np.where(nib >= 8, nib - 16, nib)

    f0 = np.array(F0, dtype=np.int32)[filt]
    f1 = np.array(F1, dtype=np.int32)[filt]
    out = np.empty(nframes * 28, dtype=np.int32)
    o1 = o2 = 0
    idx = 0
    for fr in range(nframes):
        sh = int(shift[fr])
        a0 = int(f0[fr])
        b0 = int(f1[fr])
        for k in range(28):
            x = ((int(nib[fr, k]) << 12) >> sh) + ((o1 * a0 + o2 * b0 + 32) >> 6)
            if x > 32767:
                x = 32767
            elif x < -32768:
                x = -32768
            o2, o1 = o1, x
            out[idx] = x
            idx += 1
    return out.astype(np.float32), flags


def vag_playable(pcm: np.ndarray, flags: np.ndarray, loop: bool) -> tuple[np.ndarray, int | None, int | None]:
    """Trim the unplayed end marker and locate loop points."""
    loop_start = loop_end = None
    if loop:
        starts = np.nonzero(flags & FLAG_LOOP_START)[0]
        ends = np.nonzero(flags & FLAG_LOOP_END)[0]
        if len(ends):
            loop_end = (int(ends[-1]) + 1) * 28
            pcm = pcm[:loop_end]
        if len(starts):
            loop_start = int(starts[0]) * 28
    else:
        # One-shot VAGs end with a frame flagged 0x07 that is not played.
        if len(flags) and flags[-1] == FLAG_END:
            pcm = pcm[: (len(flags) - 1) * 28]
    return pcm, loop_start, loop_end


# ---------------------------------------------------------------------------
# SQ (sequence)
# ---------------------------------------------------------------------------
@dataclass
class Sequence:
    ticks_per_quarter: int
    events: list[tuple[int, int, int, tuple[int, ...]]]
    tempo: int = 500000
    loop_start_tick: int | None = None
    loop_end_tick: int | None = None
    loop_count: int = 0

    @property
    def last_tick(self) -> int:
        return self.events[-1][0] if self.events else 0


def _read_vlq(data: bytes, pos: int) -> tuple[int, int]:
    value = 0
    while True:
        b = data[pos]
        pos += 1
        value = (value << 7) | (b & 0x7F)
        if not (b & 0x80):
            return value, pos


def _parse_block(data: bytes, start: int, end: int) -> tuple[list[tuple[int, int, int, tuple[int, ...]]], int]:
    data_offset = struct.unpack_from("<I", data, start)[0]
    tpq = struct.unpack_from("<H", data, start + 4)[0]
    pos = start + data_offset
    tick = 0
    running = 0
    skip_delta = False
    events: list[tuple[int, int, int, tuple[int, ...]]] = []
    while pos < end:
        if not skip_delta:
            delta, pos = _read_vlq(data, pos)
            tick += delta
        skip_delta = False
        if pos >= end:
            break
        b = data[pos]
        if b & 0x80:
            status = b
            pos += 1
            if status == 0xFF:
                meta = data[pos]
                pos += 1
                length, pos = _read_vlq(data, pos)
                payload = tuple(data[pos:pos + length])
                pos += length
                events.append((tick, 0xFF, meta, payload))
                if meta == 0x2F:
                    break
                continue
            if status in (0xF0, 0xF7):
                length, pos = _read_vlq(data, pos)
                pos += length
                continue
            running = status
        else:
            status = running
        hi = status & 0xF0
        count = 1 if hi in (0x80, 0xC0, 0xD0) else 2
        raw = data[pos:pos + count]
        pos += count
        values = []
        for value in raw:
            if value & 0x80:
                values.append(value & 0x7F)
                skip_delta = True
            else:
                values.append(value)
        events.append((tick, status, hi, tuple(values)))
    return events, tpq


def parse_sq(data: bytes) -> list[Sequence]:
    """Parse every Midi block of a CSQ sequence file."""
    chunks = read_chunks(data)
    midi = chunks.get(b"idiM")
    if midi is None:
        return []
    # ``read_chunks`` returns the payload, while the Midi offsets count from the
    # chunk header (12 bytes earlier).
    max_index = struct.unpack_from("<I", midi, 0)[0]
    count = max_index + 1
    offsets = [struct.unpack_from("<I", midi, 4 + 4 * i)[0] for i in range(count)]
    sequences: list[Sequence] = []
    for i, off in enumerate(offsets):
        start = off - 12
        end = (offsets[i + 1] - 12) if i + 1 < count else len(midi)
        events, tpq = _parse_block(midi, start, end)
        seq = Sequence(ticks_per_quarter=tpq or 480, events=events)
        for tick, status, hi, values in events:
            if status == 0xFF and hi == 0x51 and len(values) >= 3:
                seq.tempo = (values[0] << 16) | (values[1] << 8) | values[2]
        _find_loop(seq)
        sequences.append(seq)
    return sequences


def _find_loop(seq: Sequence) -> None:
    """Locate the NRPN loop markers (CC99/CC6 start, CC99/CC6/CC38 end)."""
    nprn = None
    loop_id = None
    for tick, status, hi, values in seq.events:
        if status == 0xFF or hi != 0xB0 or len(values) < 2:
            continue
        cc, value = values
        if cc == 99:
            nprn = value
        elif cc == 6:
            if nprn == 0:
                seq.loop_start_tick = tick
                loop_id = value
            elif nprn == 1 and value == loop_id:
                seq.loop_end_tick = tick
        elif cc == 38 and seq.loop_end_tick is not None:
            seq.loop_count = value


# ---------------------------------------------------------------------------
# synthesis
# ---------------------------------------------------------------------------
class Synth:
    """Resolve notes to VAG samples and mix one sequence.

    Samples are band-limited to the highest pitch they are played at before
    resampling, and resampling uses linear interpolation.  Without that a fast
    note folds the sample's upper harmonics back into the audible range and the
    mix turns to noise.
    """

    def __init__(self, bank: Bank, body: bytes, sample_rate: int = 44100,
                 percussion_gain: float = 2.2) -> None:
        self.bank = bank
        self.body = body
        self.sr = sample_rate
        self.percussion_gain = percussion_gain
        self._cache: dict[int, tuple[np.ndarray, int | None, int | None]] = {}

    def vag(self, index: int) -> tuple[np.ndarray, int | None, int | None]:
        if index not in self._cache:
            if index >= len(self.bank.vags):
                self._cache[index] = (np.zeros(0, dtype=np.float32), None, None)
            else:
                vag = self.bank.vags[index]
                end = vag.end if vag.end is not None else len(self.body)
                pcm, flags = decode_vag(self.body[vag.offset:end])
                self._cache[index] = vag_playable(pcm, flags, vag.loop)
        return self._cache[index]

    @staticmethod
    def _bandlimit(pcm: np.ndarray, max_pitch: float) -> np.ndarray:
        """Low-pass at ``Nyquist / max_pitch`` so fast playback cannot alias.

        The final downsample to 44.1 kHz happens upstream; here the source is
        only limited to the bandwidth the highest note will need.
        """
        cutoff = 1.0 / max_pitch
        if cutoff >= 0.98 or len(pcm) < 32:
            return pcm
        spectrum = np.fft.rfft(pcm.astype(np.float64))
        freqs = np.linspace(0.0, 1.0, len(spectrum))
        taper = 0.8 * cutoff
        gain = np.ones(len(spectrum))
        band = (freqs >= taper) & (freqs < cutoff)
        if taper < cutoff:
            gain[band] = 0.5 + 0.5 * np.cos(np.pi * (freqs[band] - taper) / (cutoff - taper))
        gain[freqs >= cutoff] = 0.0
        return np.fft.irfft(spectrum * gain, n=len(pcm)).astype(np.float32)

    @staticmethod
    def _adsr(sample: Sample) -> tuple[float, float, float, float, int]:
        """Decode the bank's ADSR registers to (attack, decay, sustain, release, release_shift).

        The bank stores both registers byte-swapped, and the shift values are
        converted to perceptual time constants (larger shift = faster).
        """
        adsr1 = ((sample.adsr1 & 0xFF) << 8) | (sample.adsr1 >> 8)
        adsr2 = ((sample.adsr2 & 0xFF) << 8) | (sample.adsr2 >> 8)
        attack_shift = (adsr1 >> 4) & 0xF
        decay_shift = (adsr1 >> 8) & 0xF
        sustain = ((adsr1 >> 12) & 0x7) / 7.0
        release_shift = (adsr2 >> 8) & 0x1F
        attack = 0.5 * (0.003 / 0.5) ** (attack_shift / 15.0)
        decay = 0.6 * (0.004 / 0.6) ** (decay_shift / 15.0)
        release = 1.5 * (0.02 / 1.5) ** (release_shift / 31.0)
        return attack, decay, sustain, release, release_shift

    def _envelope(self, total: int, hold: int, sample: Sample) -> np.ndarray:
        attack, decay, sustain, release, _ = self._adsr(sample)
        sr = self.sr
        env = np.ones(total, dtype=np.float64)
        na = min(total, hold, max(1, int(attack * sr * 3)))
        if na > 0:
            env[:na] = 1.0 - np.exp(-np.arange(na) / (attack * sr))
        if sustain < 0.999:
            nd = min(max(0, hold - na), total - na, max(1, int(decay * sr * 3)))
            if nd > 0:
                env[na:na + nd] *= sustain + (1.0 - sustain) * np.exp(-np.arange(nd) / (decay * sr))
            if na + nd < min(hold, total):
                env[na + nd:min(hold, total)] *= sustain
        if total > hold:
            level = env[hold - 1] if hold > 0 else 1.0
            env[hold:] = level * np.exp(-np.arange(total - hold) / (release * sr))
        return env

    def render(self, seq: Sequence, stop_tick: int | None = None,
               vibrato_rate: float = 5.4, vibrato_depth: float = 0.3) -> np.ndarray:
        """Render to a float32 ``(frames, 2)`` array.

        Notes get the bank's ADSR (including a release tail past note-off),
        pitch bend and CC1 vibrato; the two make the sequence far less static
        than raw sample playback.
        """
        # tick -> seconds map (handles tempo changes).
        tempos: dict[int, int] = {}
        for tick, status, hi, values in seq.events:
            if status == 0xFF and hi == 0x51 and len(values) >= 3:
                tempos[tick] = (values[0] << 16) | (values[1] << 8) | values[2]
        base_tempo = seq.tempo or 500000
        changes = sorted(tempos.items())

        def tick_seconds(tick: int) -> float:
            seconds = 0.0
            prev_tick = 0
            rate = base_tempo / 1e6 / seq.ticks_per_quarter
            for change_tick, tempo in changes:
                if change_tick >= tick:
                    break
                seconds += (change_tick - prev_tick) * rate
                prev_tick = change_tick
                rate = tempo / 1e6 / seq.ticks_per_quarter
            return seconds + (tick - prev_tick) * rate

        end_tick = stop_tick if stop_tick is not None else seq.last_tick
        duration = tick_seconds(end_tick) + 3.0
        total = int(duration * self.sr) + 1
        left = np.zeros(total, dtype=np.float64)
        right = np.zeros(total, dtype=np.float64)

        channel_program = [0] * 16
        channel_volume = [100] * 16
        channel_pan = [64] * 16
        channel_bend = [0.0] * 16
        channel_mod = [0] * 16
        pending: dict[tuple[int, int], list[tuple[int, int, int, int, int, float, int]]] = {}
        # (start_tick, end_tick, ch, note, velocity, program, volume, pan, bend, mod)
        voices: list[tuple[int, int, int, int, int, int, int, int, float, int]] = []

        for tick, status, hi, values in seq.events:
            if status == 0xFF:
                continue
            ch = status & 0x0F
            if hi == 0xC0:
                channel_program[ch] = values[0]
            elif hi == 0xE0:
                raw = values[0] | (values[1] << 7)
                channel_bend[ch] = (raw - 8192) / 8192.0 * 2.0  # +/- 2 semitones
            elif hi == 0x90 and values[1] != 0:
                pending.setdefault((ch, values[0]), []).append(
                    (tick, values[1], channel_program[ch], channel_volume[ch],
                     channel_pan[ch], channel_bend[ch], channel_mod[ch])
                )
            elif hi == 0x80 or (hi == 0x90 and values[1] == 0):
                queue = pending.get((ch, values[0]))
                if queue:
                    start_tick, velocity, program, volume, pan, bend, mod = queue.pop(0)
                    voices.append((start_tick, tick, ch, values[0], velocity, program,
                                   volume, pan, bend, mod))
            elif hi == 0xB0:
                cc = values[0]
                if cc == 7:
                    channel_volume[ch] = values[1]
                elif cc == 10:
                    channel_pan[ch] = values[1]
                elif cc == 1:
                    channel_mod[ch] = values[1]

        for (ch, note), queue in pending.items():
            for start_tick, velocity, program, volume, pan, bend, mod in queue:
                voices.append((start_tick, end_tick, ch, note, velocity, program,
                               volume, pan, bend, mod))

        # Highest pitch each sample is played at drives its band-limit.
        max_pitch: dict[int, float] = {}
        resolved = []
        for voice in voices:
            note = voice[3]
            program = voice[5]
            bend = voice[8]
            mod = voice[9]
            sample = self.bank.resolve(program, note)
            resolved.append(sample)
            if sample is None:
                continue
            vib = (mod / 127.0) * vibrato_depth if mod else 0.0
            pitch = 2.0 ** ((note - sample.base + abs(bend) + vib) / 12.0)
            if pitch > max_pitch.get(sample.vag, 1.0):
                max_pitch[sample.vag] = pitch

        filtered: dict[int, tuple[np.ndarray, int | None, int | None]] = {}
        for index, pitch in max_pitch.items():
            pcm, loop_start, loop_end = self.vag(index)
            filtered[index] = (self._bandlimit(pcm, pitch), loop_start, loop_end)

        for voice, sample in zip(voices, resolved):
            if sample is None:
                continue
            start_tick, end_tick, ch, note, velocity, program, volume, pan, bend, mod = voice
            pcm, loop_start, loop_end = filtered.get(sample.vag, (np.zeros(0), None, None))
            if len(pcm) < 2:
                continue
            rate = self.bank.vags[sample.vag].rate
            start = int(tick_seconds(start_tick) * self.sr)
            end = int(tick_seconds(end_tick) * self.sr)
            hold = end - start
            if hold <= 0:
                continue

            _, _, _, release, _ = self._adsr(sample)
            release_n = min(int(release * self.sr * 3), int(1.5 * self.sr))
            length = hold + release_n

            # Time-varying playback ratio from pitch bend and CC1 vibrato.
            semitones = np.full(length, note - sample.base + bend, dtype=np.float64)
            vib_depth = (mod / 127.0) * vibrato_depth if mod else 0.0
            if vib_depth > 0.01:
                t = np.arange(length, dtype=np.float64) / self.sr
                semitones += vib_depth * np.sin(2.0 * np.pi * vibrato_rate * t)
            inst_ratio = (2.0 ** (semitones / 12.0)) * (rate / self.sr)
            position = np.empty(length, dtype=np.float64)
            position[0] = 0.0
            np.cumsum(inst_ratio[:-1], out=position[1:])

            looped = loop_start is not None and loop_end is not None and loop_end > loop_start
            if looped:
                span = loop_end - loop_start
                position = np.where(position >= loop_end,
                                    loop_start + np.mod(position - loop_start, span), position)
            valid = position < len(pcm) - 3
            if not valid.all():
                position = position[valid]
                length = len(position)
                if length == 0:
                    continue

            # Catmull-Rom cubic interpolation; close to the SPU2's four-point
            # interpolation and much smoother than nearest/linear.
            i1 = position.astype(np.int64)
            frac = (position - i1).astype(np.float32)
            i0 = i1 - 1
            i2 = i1 + 1
            i3 = i1 + 2
            i0 = np.maximum(i0, 0)
            if looped:
                i2 = np.where(i2 >= loop_end, loop_start + (i2 - loop_end), i2)
                i3 = np.where(i3 >= loop_end, loop_start + (i3 - loop_end), i3)
            else:
                i2 = np.minimum(i2, len(pcm) - 1)
                i3 = np.minimum(i3, len(pcm) - 1)
            p0 = pcm[i0]
            p1 = pcm[i1]
            p2 = pcm[i2]
            p3 = pcm[i3]
            segment = 0.5 * (
                2.0 * p1
                + (-p0 + p2) * frac
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * frac * frac
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * frac * frac * frac
            ).astype(np.float64)

            env = self._envelope(length, hold, sample)
            segment *= env

            # MIDI channel volume and velocity follow the standard square-law
            # curve; applying them linearly squashes the dynamics and buries
            # the drums under the sustained parts.
            program_info = self.bank.programs[program]
            gain = (
                (sample.volume / 127.0)
                * (program_info.volume / 127.0)
                * (min(velocity, 127) / 127.0) ** 2
                * (volume / 127.0) ** 2
            )
            if program_info.percussive:
                gain *= self.percussion_gain
            pan_value = max(-1.0, min(1.0, ((sample.pan - 64) + (pan - 64)) / 64.0))
            gl = gain * (1.0 - pan_value) * 0.5
            gr = gain * (1.0 + pan_value) * 0.5

            stop = start + length
            if stop > total:
                segment = segment[: total - start]
                length = len(segment)
                stop = start + length
            if length <= 0:
                continue
            left[start:stop] += segment * gl
            right[start:stop] += segment * gr

        return np.stack([left, right], axis=1).astype(np.float32)
