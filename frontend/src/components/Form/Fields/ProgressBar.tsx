import { useRef, useState } from 'react';
import type { CSSProperties } from 'react';
import { IconCheck } from '@tabler/icons-react';

import classes from './FieldProgress.module.css';

export interface ProgressTone {
  from: string;
  to: string;
}

const TONES: { upTo: number; color: string }[] = [
  { upTo: 25, color: 'orange' },
  { upTo: 50, color: 'yellow' },
  { upTo: 75, color: 'blue' },
  { upTo: 99, color: 'cyan' },
  { upTo: 100, color: 'teal' },
];

export function progressTone(value: number): ProgressTone {
  const stop =
    TONES.find(item => value <= item.upTo) ?? TONES[TONES.length - 1];
  return {
    from: `var(--mantine-color-${stop.color}-7)`,
    to: `var(--mantine-color-${stop.color}-4)`,
  };
}

export function clampProgress(raw: unknown): number | null {
  if (raw === null || raw === undefined || raw === '') return null;
  const num = Number(raw);
  if (!Number.isFinite(num)) return null;
  return Math.max(0, Math.min(100, Math.round(num)));
}

export type ProgressSize = 'xs' | 'sm' | 'md' | 'lg' | 'xl' | number;

const HEIGHT_BY_SIZE: Record<string, number> = {
  xs: 3,
  sm: 5,
  md: 8,
  lg: 12,
  xl: 16,
};

export const progressHeight = (size: ProgressSize = 'xl'): number =>
  typeof size === 'number' ? size : (HEIGHT_BY_SIZE[size] ?? 16);

interface ProgressBarProps {
  value: number;
  height?: number;
  label?: string;
}

export function ProgressBar({ value, height = 6, label }: ProgressBarProps) {
  const tone = progressTone(value);

  return (
    <div
      className={classes.track}
      style={{ height }}
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={value}
      aria-valuetext={`${value}%`}
      aria-label={label}>
      <div
        className={classes.fill}
        style={{
          width: `${value}%`,
          backgroundImage: `linear-gradient(90deg, ${tone.from}, ${tone.to})`,
        }}
      />
    </div>
  );
}

export function ProgressValue({ value }: { value: number }) {
  const tone = progressTone(value);
  const done = value >= 100;

  return (
    <span className={classes.value}>
      {done ? (
        <IconCheck
          className={classes.check}
          size={12}
          stroke={3}
          color={tone.from}
        />
      ) : (
        <span className={classes.dot} style={{ backgroundColor: tone.from }} />
      )}
      {value}%
    </span>
  );
}

export function ProgressLine({ value, height = 6, label }: ProgressBarProps) {
  return (
    <div className={classes.line}>
      <ProgressBar value={value} height={height} label={label} />
      <ProgressValue value={value} />
    </div>
  );
}

interface ProgressSliderProps {
  value: number;
  height: number;
  step: number;
  disabled?: boolean;
  label?: string;
  onCommit: (value: number) => void;
}

export function ProgressSlider({
  value,
  height,
  step,
  disabled,
  label,
  onCommit,
}: ProgressSliderProps) {
  const [current, setCurrent] = useState(value);
  const latest = useRef(value);
  const committed = useRef(value);

  const handleChange = (next: number) => {
    latest.current = next;
    setCurrent(next);
  };

  const commit = () => {
    if (latest.current !== committed.current) {
      committed.current = latest.current;
      onCommit(latest.current);
    }
  };

  const tone = progressTone(current);
  const thumb = Math.min(28, Math.max(16, Math.round(height * 1.6)));

  return (
    <div className={classes.line}>
      <input
        type="range"
        className={classes.range}
        min={0}
        max={100}
        step={step}
        value={current}
        disabled={disabled}
        aria-label={label}
        onChange={event => handleChange(Number(event.currentTarget.value))}
        onPointerUp={commit}
        onKeyUp={commit}
        onBlur={commit}
        style={
          {
            '--track-height': `${height}px`,
            '--thumb-size': `${thumb}px`,
            '--p': `${current / 100}`,
            '--tone-from': tone.from,
            '--tone-to': tone.to,
          } as CSSProperties
        }
      />
      <ProgressValue value={current} />
    </div>
  );
}
