// ==============================================================================
// Internal Event Bus for Decoupled Message Passing
// ==============================================================================

import type { SensorPayload, StatusPayload } from '../types';

// A clip reading, after it is stored in clothes_raw (time = server arrival time, ISO UTC).
export interface ClothesRawEvent {
  clip_id: string;
  id: string;
  timestamp: string;
  hx711_raw: number | null;
  ads1115_raw: number | null;
  touch_raw: number | null;
}

// Firmware state changed: a clip reported on its fw topic, a rollout was queued, a job was
// cancelled, or an image was uploaded. Pages reload GET /clothes/firmware.
export interface FirmwareUpdateEvent {
  reason: 'report' | 'rollout' | 'cancel' | 'upload';
  clip_id: string | null;
  timestamp: string;
}

// Something in clips / garments / drying_sessions (or a clip's calibration) was written, or a
// drying notice was created or read ('notice'). A light notice for other tabs to reload; it carries no data.
export interface DryingChangedEvent {
  entity: 'clip' | 'garment' | 'session' | 'demo' | 'notice';
  action: 'create' | 'update' | 'delete';
  id: string | null;
  timestamp: string;
}

// The predictor service wrote something the pages show (services/clothes/predictionWatch.ts).
// sessions: reload active sessions (their `live`); status: reload GET /clothes/prediction/status.
export interface PredictionChangedEvent {
  sessions: boolean;
  status: boolean;
  timestamp: string;
}

export interface EventMap {
  sensor: SensorPayload;
  status: StatusPayload;
  online: { device_id: string; timestamp: string };
  offline: { device_id: string; timestamp: string };
  command_ack: { device_id: string; action: string; success: boolean; timestamp: string };
  clothes_raw: ClothesRawEvent;
  firmware_update: FirmwareUpdateEvent;
  drying_changed: DryingChangedEvent;
  prediction_changed: PredictionChangedEvent;
}

export type EventType = keyof EventMap;

export type EventHandler<T> = (data: T) => void | Promise<void>;

export class EventBus {
  private handlers = new Map<EventType, Set<EventHandler<any>>>();

  on<K extends EventType>(event: K, handler: EventHandler<EventMap[K]>): () => void {
    if (!this.handlers.has(event)) {
      this.handlers.set(event, new Set());
    }
    this.handlers.get(event)!.add(handler);

    // Return unbind function
    return () => {
      this.off(event, handler);
    };
  }

  off<K extends EventType>(event: K, handler: EventHandler<EventMap[K]>): void {
    const set = this.handlers.get(event);
    if (set) {
      set.delete(handler);
    }
  }

  emit<K extends EventType>(event: K, data: EventMap[K]): void {
    const set = this.handlers.get(event);
    if (set) {
      for (const handler of set) {
        try {
          const res = handler(data);
          if (res instanceof Promise) {
            res.catch((err) => console.error(`[EventBus] Error in async handler for ${event}:`, err));
          }
        } catch (err) {
          console.error(`[EventBus] Error in sync handler for ${event}:`, err);
        }
      }
    }
  }

  clear(): void {
    this.handlers.clear();
  }
}

// Global default instance
export const globalEventBus = new EventBus();
