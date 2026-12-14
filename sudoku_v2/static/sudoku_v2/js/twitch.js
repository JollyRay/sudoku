import { createEventBindings } from './events.js?v=12';

const STATUS = { connecting: 'Подключение…', connected: 'Подключён' };
export function mountTwitchSettings(root, { network, config }) {
    const $ = (id) => root.querySelector(`#${id}`);
    const { bind, dispose: disposeBindings } = createEventBindings();
    let disposed = false, busy = false, reading = false, wasReady = false, signature = '';
    const channelInput = $('twitch-channel'), cooldownInput = $('twitch-cooldown');
    const canManage = () => config.runtime.ready && (!config.runtime.hostName || config.isHost);
    const mine = (binding) => binding.owner === config.username;
    const channelName = () => channelInput.value.trim().toLowerCase();
    const validChannel = () => /^[a-z0-9_]{1,25}$/.test(channelName()) &&
        Number.isInteger(cooldownInput.valueAsNumber) && cooldownInput.validity.valid;
    const selected = () => config.runtime.twitch.bindings.find((b) => b.channel === channelName());
    // Keep unsaved input local, even when another player's channel changes.
    let draftStarted = false;
    function selectChannel(binding) {
        channelInput.value = binding?.channel ?? '';
        cooldownInput.value = binding?.cooldownSeconds ?? 0;
    }
    function rememberChannel() {
        config.setPreference('twitchChannel', channelInput.value);
        config.setPreference('twitchCooldown', cooldownInput.valueAsNumber);
    }
    function restoreChannel(bindings) {
        channelInput.value = config.preferences.twitchChannel;
        cooldownInput.value = config.preferences.twitchCooldown;
        const saved = selected();
        const own = saved && mine(saved) ? saved : bindings.find(mine);
        if (saved || own) selectChannel(own);
    }
    const refresh = async () => {
        if (disposed || reading || busy || !config.runtime.ready) return;
        reading = true;
        try {
            await network.getTwitchStatus();
        } catch {
            // Keep the last known bindings until the next refresh.
        } finally {
            reading = false;
        }
    };
    const mutate = async (action) => {
        if (busy || disposed || !canManage()) return;
        busy = true;
        render();
        try {
            await action();
        } catch {
            // The draft stays editable if the server rejects the change.
        } finally {
            busy = false;
            if (!disposed) render();
        }
    };
    bind(channelInput, 'input', () => {
        draftStarted = true;
        const pasted = channelInput.value.trim().match(/^(?:(?:https?:\/\/)?(?:www\.)?twitch\.tv\/|[@#])([a-z0-9_]{1,25})\/?(?:[?#].*)?$/i);
        if (pasted) channelInput.value = pasted[1];
        const binding = selected();
        if (binding && mine(binding)) cooldownInput.value = binding.cooldownSeconds;
        render();
    });
    bind(cooldownInput, 'input', () => {
        draftStarted = true;
        render();
    });
    bind($('twitch-connect'), 'click', () => {
        const channel = channelName(), cooldown = cooldownInput.valueAsNumber;
        if (!validChannel()) return;
        void mutate(async () => {
            await network.connectTwitch(channel, cooldown);
            if (disposed) return;
            channelInput.value = channel;
            rememberChannel();
        });
    });
    bind($('twitch-disconnect'), 'click', () => {
        const binding = selected();
        if (!binding || !mine(binding)) return;
        void mutate(async () => {
            await network.disconnectTwitch(binding.channel);
            if (disposed) return;
            selectChannel(config.runtime.twitch.bindings.find(mine));
            rememberChannel();
        });
    });
    bind($('twitch-refresh'), 'click', () => void refresh());
    bind($('twitch-bindings'), 'click', (e) => {
        const button = e.target.closest('[data-twitch-channel]');
        if (!button || busy) return;
        draftStarted = true;
        selectChannel(config.runtime.twitch.bindings.find((b) => mine(b) && b.channel === button.dataset.twitchChannel));
        render();
        channelInput.focus();
    });
    function renderChannels(bindings) {
        const own = bindings.filter(mine), others = bindings.filter((b) => !mine(b));
        $('open-twitch').textContent = own.length ? 'Мой Twitch' : '＋ Twitch';
        $('twitch-bindings').hidden = !own.length;
        const options = own.map((b) => b.channel);
        if (options.length) options.push('');
        $('twitch-bindings').replaceChildren(...options.map((channel) => {
            const button = document.createElement('button');
            button.type = 'button';
            button.dataset.twitchChannel = channel;
            button.textContent = channel || '＋ Добавить канал';
            return button;
        }));
        $('twitch-others').hidden = !others.length;
        $('twitch-links').replaceChildren(...others.map(({ owner, channel }) => {
            const row = document.createElement('div'), link = document.createElement('a');
            link.href = `https://www.twitch.tv/${channel}`;
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            link.textContent = `twitch.tv/${channel}`;
            row.append(owner, ' · ', link);
            return row;
        }));
    }
    function render() {
        const ready = config.runtime.ready;
        const becameReady = ready && !wasReady;
        wasReady = ready;
        const allowed = canManage();
        $('open-twitch').hidden = !allowed;
        $('twitch-controls').hidden = !allowed;
        const { bindings } = config.runtime.twitch;
        const next = JSON.stringify(bindings.map(({ owner, channel }) => [owner, channel]));
        if (next !== signature) {
            signature = next;
            renderChannels(bindings);
        }
        if (ready && !draftStarted && config.runtime.twitch.serverNow) {
            restoreChannel(bindings);
            draftStarted = true;
        }
        const binding = selected(), foreign = binding && !mine(binding);
        const activeChannel = binding && !foreign ? binding.channel : '';
        for (const button of $('twitch-bindings').children) {
            button.disabled = busy;
            button.setAttribute('aria-pressed', String(button.dataset.twitchChannel === activeChannel));
        }
        const connectButton = $('twitch-connect');
        if (busy) {
            connectButton.textContent = 'Сохраняем…';
        } else if (binding && !foreign) {
            connectButton.textContent = 'Обновить КД';
        } else {
            connectButton.textContent = 'Подключить';
        }
        connectButton.disabled = busy || !allowed || Boolean(foreign) || !validChannel();
        $('twitch-disconnect').disabled = busy || !allowed || !binding || Boolean(foreign);
        $('twitch-refresh').disabled = busy || !ready;
        channelInput.disabled = busy;
        cooldownInput.disabled = busy || Boolean(foreign);
        $('twitch-status').textContent = STATUS[binding?.status] ?? 'Канал не подключён';
        if (becameReady) void refresh();
    }
    const unsubscribe = config.subscribe((reason) => {
        if (reason === 'twitch' || wasReady !== config.runtime.ready) render();
    }), timer = setInterval(() => void refresh(), 10000);
    render();
    return () => {
        disposed = true;
        clearInterval(timer);
        unsubscribe();
        disposeBindings();
    };
}
