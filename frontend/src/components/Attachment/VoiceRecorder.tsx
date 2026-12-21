import { useEffect, useRef, useState } from 'react';
import { ActionIcon, Box, Group, Text, Tooltip } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import {
  IconMicrophone,
  IconPlayerStop,
  IconTrash,
  IconVideo,
} from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import classes from './VoiceRecorder.module.css';

export interface ChatRecording {
  file: Blob;
  name: string;
  mimetype: string;
  size: number;
  is_voice: boolean;
  is_video_note: boolean;
}

interface VoiceRecorderProps {
  onRecordingReady: (recording: ChatRecording | null) => void;
  disabled?: boolean;
  allowVideo?: boolean;
}

const VIDEO_NOTE_LIMIT_MS = 60_000;

function formatTime(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins}:${String(secs).padStart(2, '0')}`;
}

export function VoiceRecorder({
  onRecordingReady,
  disabled,
  allowVideo,
}: VoiceRecorderProps) {
  const { t } = useTranslation('chat');
  const [mode, setMode] = useState<'audio' | 'video' | null>(null);
  const [duration, setDuration] = useState(0);
  const [previewUrl, setPreviewUrl] = useState<string>();
  const [starting, setStarting] = useState(false);
  const [stopping, setStopping] = useState(false);
  const media = useRef<MediaRecorder | null>(null);
  const request = useRef(0);

  useEffect(() => {
    return () => {
      request.current++;
      const recorder = media.current;
      if (recorder) {
        recorder.onstop = null;
        if (recorder.state === 'recording') recorder.stop();
        recorder.stream.getTracks().forEach(track => track.stop());
      }
    };
  }, []);

  useEffect(() => {
    if (previewUrl) return () => URL.revokeObjectURL(previewUrl);
  }, [previewUrl]);

  useEffect(() => {
    if (!mode || previewUrl) return;
    const started = Date.now();
    const interval = window.setInterval(() => {
      setDuration(Math.floor((Date.now() - started) / 1000));
    }, 250);
    const limit = mode === 'video' ? window.setTimeout(() => {
      if (media.current?.state === 'recording') media.current.stop();
    }, VIDEO_NOTE_LIMIT_MS) : undefined;
    return () => {
      window.clearInterval(interval);
      window.clearTimeout(limit);
    };
  }, [mode, previewUrl]);

  const reset = () => {
    const recorder = media.current;
    if (recorder) {
      recorder.onstop = null;
      if (recorder.state === 'recording') recorder.stop();
      recorder.stream.getTracks().forEach(track => track.stop());
      media.current = null;
    }
    setMode(null);
    setPreviewUrl(undefined);
    setStopping(false);
    setDuration(0);
    onRecordingReady(null);
  };

  const start = async (kind: 'audio' | 'video') => {
    setStarting(true);
    const id = ++request.current;
    let stream: MediaStream | undefined;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: true,
        video: kind === 'video' && {
          width: { ideal: 640 },
          height: { ideal: 480 },
          facingMode: 'user',
        },
      });
      if (id !== request.current) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }

      const mimeType = [`${kind}/webm`, `${kind}/mp4`].find(type =>
        MediaRecorder.isTypeSupported(type),
      );
      if (!mimeType) throw new Error('Unsupported recording format');

      const recorder = new MediaRecorder(stream, { mimeType });
      const chunks: Blob[] = [];
      recorder.ondataavailable = event => {
        if (event.data.size) chunks.push(event.data);
      };
      recorder.onstop = () => {
        recorder.stream.getTracks().forEach(track => track.stop());
        const file = new Blob(chunks, { type: mimeType });
        setStopping(false);
        if (!file.size) {
          reset();
          notifications.show({ message: t('recordingFailed'), color: 'red' });
          return;
        }
        setPreviewUrl(URL.createObjectURL(file));
        onRecordingReady({
          file,
          name: `${kind}-recording.${mimeType.split('/')[1]}`,
          mimetype: mimeType,
          size: file.size,
          is_voice: kind === 'audio',
          is_video_note: kind === 'video',
        });
      };
      recorder.onerror = () => {
        reset();
        notifications.show({ message: t('recordingFailed'), color: 'red' });
      };
      recorder.start();
      media.current = recorder;
      setMode(kind);
    } catch {
      stream?.getTracks().forEach(track => track.stop());
      if (id === request.current) {
        notifications.show({ message: t('recordingFailed'), color: 'red' });
      }
    } finally {
      if (id === request.current) setStarting(false);
    }
  };

  if (!mode) {
    return (
      <Group gap={0} wrap="nowrap">
        <Tooltip label={t('recordVoice')}>
          <ActionIcon
            variant="subtle"
            size="lg"
            aria-label={t('recordVoice')}
            disabled={disabled || starting}
            onClick={() => void start('audio')}>
            <IconMicrophone size={20} />
          </ActionIcon>
        </Tooltip>
        {allowVideo && (
          <Tooltip label={t('recordVideoNote')}>
            <ActionIcon
              variant="subtle"
              size="lg"
              aria-label={t('recordVideoNote')}
              disabled={disabled || starting}
              onClick={() => void start('video')}>
              <IconVideo size={20} />
            </ActionIcon>
          </Tooltip>
        )}
      </Group>
    );
  }

  return (
    <Box className={classes.container} data-recorded={Boolean(previewUrl) || undefined}>
      <Group gap="xs" wrap="nowrap" miw={0} className={classes.row}>
        {previewUrl ? (
          mode === 'video' ? (
            <video
              src={previewUrl}
              controls
              playsInline
              className={classes.videoPreview}
            />
          ) : (
            <audio src={previewUrl} controls className={classes.audioPreview} />
          )
        ) : (
          <>
            <Box className={classes.recordingIndicator} />
            <Text size="sm" fw={500} c="red">
              {formatTime(duration)}
            </Text>
            <Tooltip label={t('stopRecording')}>
              <ActionIcon
                variant="filled"
                color="red"
                aria-label={t('stopRecording')}
                disabled={stopping}
                onClick={() => {
                  if (media.current?.state === 'recording') {
                    setStopping(true);
                    media.current.stop();
                  }
                }}>
                <IconPlayerStop size={16} />
              </ActionIcon>
            </Tooltip>
          </>
        )}
        <Tooltip label={t('cancel')}>
          <ActionIcon
            variant="subtle"
            color="gray"
            aria-label={t('cancel')}
            disabled={disabled}
            onClick={reset}>
            <IconTrash size={16} />
          </ActionIcon>
        </Tooltip>
      </Group>
    </Box>
  );
}

export default VoiceRecorder;
