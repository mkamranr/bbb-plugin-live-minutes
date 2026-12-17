// Plugin entry component: talks to the BigBlueButton plugin SDK, registers the
// UI pieces once, connects to the Live Minutes server and runs the microphone tap.
import * as React from 'react';
import { useEffect, useRef } from 'react';
import * as ReactDOM from 'react-dom/client';
import {
  ActionsBarButton, ActionsBarPosition, BbbPluginSdk, FloatingWindow, GenericContentSidekickArea,
  IntlLocaleUiDataNames, OptionsDropdownOption, PluginApi,
} from 'bigbluebutton-html-plugin-sdk';
import { LiveClient } from './lib/client';
import { t } from './lib/i18n';
import { MicTap } from './lib/mic';
import { getPrefs, setPrefs, usePrefs } from './lib/prefs';
import { adminSettings, runtime } from './lib/runtime';
import { setState, useStore } from './lib/store';
import { Panel } from './ui/Panel';
import { SubtitleBar } from './ui/SubtitleBar';

const PANEL_ID = 'live-minutes-panel';
const MIC_OFF_DELAY_MS = 1500; // keep listening briefly after mute so the last word is not cut

export function Main({ uuid }: { uuid: string }): null {
  BbbPluginSdk.initialize(uuid);
  const api: PluginApi = BbbPluginSdk.getPluginApi(uuid);

  const settingsResp = api.usePluginSettings ? api.usePluginSettings() : undefined;
  const locale = api.useUiData
    ? api.useUiData(IntlLocaleUiDataNames.CURRENT_LOCALE, { locale: 'en', fallbackLocale: 'en' })
    : { locale: 'en', fallbackLocale: 'en' };
  const me = api.useCurrentUser ? api.useCurrentUser()?.data : undefined;
  const voices = api.useTalkingIndicator ? api.useTalkingIndicator()?.data : undefined;
  const prefs = usePrefs();
  const room = useStore((s) => s.room);
  const conn = useStore((s) => s.conn);
  const panelIds = useRef<string[]>([]);
  const mic = useRef(new MicTap());
  const micTimer = useRef<number | undefined>();

  const settingsLoaded = !settingsResp || !settingsResp.loading;
  const admin = adminSettings(settingsResp?.data as Record<string, unknown> | undefined);
  runtime.admin = admin;

  // BigBlueButton's language -> ours
  useEffect(() => { setState({ locale: locale?.locale || 'en' }); }, [locale?.locale]);

  // one connection per server path, opened once the admin settings are known
  useEffect(() => {
    if (!settingsLoaded) return undefined;
    const client = new LiveClient(admin.serverPath, () => (api.getSessionToken ? api.getSessionToken() : undefined));
    runtime.client = client;
    const p = getPrefs();
    client.connect({ lang: p.readLang, speak: p.speak });
    return () => { client.close(); runtime.client = null; };
  }, [settingsLoaded, admin.serverPath]);

  // UI pieces: registered once (re-registering would remount the panel)
  useEffect(() => {
    api.setFloatingWindows([new FloatingWindow({
      id: 'live-minutes-subtitles', top: 0, left: 0, movable: false, backgroundColor: 'transparent',
      boxShadow: 'none', zIndex: 900,
      contentFunction: (el: HTMLElement) => {
        const root = ReactDOM.createRoot(el);
        root.render(<SubtitleBar />);
        return root;
      },
    })]);
    panelIds.current = api.setGenericContentItems([new GenericContentSidekickArea({
      id: PANEL_ID, name: 'Live Minutes', section: 'Live Minutes', buttonIcon: 'closed_caption', open: false,
      contentFunction: (el: HTMLElement) => {
        const root = ReactDOM.createRoot(el);
        root.render(<Panel />);
        return root;
      },
    })]) || [];
  }, []);

  // action bar CC button + options menu entry (labels follow the language)
  const show = prefs.show === null ? admin.showSubtitlesByDefault : prefs.show;
  useEffect(() => {
    api.setActionsBarItems([new ActionsBarButton({
      id: 'live-minutes-cc', icon: 'closed_caption', position: ActionsBarPosition.RIGHT,
      tooltip: show ? t('hideSubtitles') : t('showSubtitles'),
      onClick: () => setPrefs({ show: !show }),
    })]);
    const open = api.uiCommands?.sidekickArea && (api.uiCommands.sidekickArea as any).panel?.open;
    if (typeof open === 'function') {          // BigBlueButton 4.0: open our panel from the menu
      api.setOptionsDropdownItems([new OptionsDropdownOption({
        id: 'live-minutes-open', label: t('openPanel'), icon: 'closed_caption',
        onClick: () => open(panelIds.current[0] || PANEL_ID),
      })]);
    }
  }, [show, locale?.locale]);

  // microphone: only while transcription is on, this user is in audio and unmuted,
  // and has not opted out
  const myVoice = me && voices ? voices.find((v) => v.userId === me.userId) : undefined;
  const unmuted = !!myVoice && !myVoice.muted;
  const wantMic = conn === 'open' && !!room?.capturing && unmuted && prefs.transcribeMe;
  useEffect(() => {
    const client = runtime.client;
    if (!client) return;
    window.clearTimeout(micTimer.current);
    if (wantMic) {
      if (!mic.current.running) {
        mic.current.start((buf) => runtime.client?.sendAudio(buf))
          .then(() => { client.setMic(true); setState({ micOn: true, micError: '' }); })
          .catch((e: Error) => setState({ micOn: false, micError: e.message || String(e) }));
      } else {
        client.setMic(true);
      }
    } else if (mic.current.running) {
      micTimer.current = window.setTimeout(() => {
        client.setMic(false);
        mic.current.stop();
        setState({ micOn: false });
      }, MIC_OFF_DELAY_MS);
    }
  }, [wantMic]);

  useEffect(() => () => mic.current.stop(), []);

  return null;
}
