import type { CSSProperties } from 'react';
import classes from './ModernLayout.module.css';

const strokes = [
  {
    letter: 'M -105 -112 H 112 Q 119 -112 116 -105 L 91 -62 Q 89 -58 83 -58 H -105 Q -113 -58 -113 -66 V -104 Q -113 -112 -105 -112 Z',
    horizontal: 'M -127 -64 H 127 Q 135 -64 135 -56 L 135 -21 Q 135 -13 127 -13 H -127 Q -135 -13 -135 -21 V -56 Q -135 -64 -127 -64 Z',
    vertical: 'M -108 -77 H 108 Q 116 -77 116 -69 L 116 -20 Q 116 -12 108 -12 H -108 Q -116 -12 -116 -20 V -69 Q -116 -77 -108 -77 Z',
  },
  {
    letter: 'M -105 -18 H 49 Q 56 -18 53 -11 L 28 29 Q 26 33 20 33 H -105 Q -113 33 -113 25 V -10 Q -113 -18 -105 -18 Z',
    horizontal: 'M -95 22 H 95 Q 103 22 103 30 L 103 64 Q 103 72 95 72 H -95 Q -103 72 -103 64 V 30 Q -103 22 -95 22 Z',
    vertical: 'M -69 12 H 69 Q 77 12 77 20 L 77 69 Q 77 77 69 77 H -69 Q -77 77 -77 69 V 20 Q -77 12 -69 12 Z',
  },
] as const;

const marks = Array.from({ length: 12 }, (_, index) => {
  const horizontal = index % 2 === 0;
  return {
    position: index,
    style: {
      '--print-delay': `-${index * 2}s`,
      '--print-angle': horizontal ? '0deg' : '-90deg',
      '--print-position': `${12 + index * 11.4}%`,
    } as CSSProperties,
    direction: horizontal ? 'horizontal' as const : 'vertical' as const,
  };
});

export function FaraPrint({ count = 3 }: { count?: number }) {
  return (
    <span className={classes.faraPrint} aria-hidden="true">
      {marks.slice(0, count).map(({ position, style, direction }) => (
        <svg key={position} viewBox="-145 -145 290 290" focusable="false"
          style={style}>
          <rect className={classes.printStem} x="-113" y="-112" width="55" height="224" rx="9" />
          <g className={classes.printBars}>
            {strokes.map(({ letter, [direction]: abstract }) => (
              <path key={letter} d={letter} className={classes.printStroke}
                style={{ '--print-letter': `path("${letter}")`, '--print-abstract': `path("${abstract}")` } as CSSProperties} />
            ))}
          </g>
        </svg>
      ))}
    </span>
  );
}
