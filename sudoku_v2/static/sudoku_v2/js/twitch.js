import { createEventBindings } from './events.js?v=12';

const STATUS = { disabled: 'Канал добавлен. Бот не запущен.', connecting: 'Подключение…', connected: 'Подключён', auth_error: 'Ошибка авторизации бота', error: 'Ошибка подключения' };
const REASON = {
    join_timeout: 'Twitch не подтвердил канал. Проверьте название и переподключите его.',
    channel_limit: 'Достигнут лимит каналов бота.',
    rate_limit: 'Ожидаем разрешённого времени подключения.',
    authentication: 'Оператору нужно проверить OAuth бота.',
    connection: 'Бот восстанавливает связь с Twitch.',
    channel_unavailable: 'Twitch сообщил, что канал недоступен.',
    validation_unavailable: 'Не удалось проверить авторизацию Twitch.'
};
export function mountTwitchSettings(root, { network, config }) {
    const $ = (id) => root.querySelector(`#${id}`);
    const { bind, dispose: disposeBindings } = createEventBindings();
    let disposed = false, busy = false, reading = false, wasReady = false, message = '', refreshError = '', signature = '';
    const channelInput = $('twitch-channel'), cooldownInput = $('twitch-cooldown');
    const canManage = () => config.runtime.ready && (!config.runtime.hostName || config.isHost);
    const mine = (binding) => binding.owner === config.username;
    const channelName = () => channelInput.value.trim().toLowerCase();
    const selected = () => config.runtime.twitch.bindings.find((b) => b.channel === channelName());
    // Keep unsaved input local, even when another player's channel changes.
    let draftStarted = false;
    function selectChannel(binding) {
        channelInput.value = binding?.channel ?? '';
        cooldownInput.value = binding?.cooldownSeconds ?? 0;
        message = '';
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
            if (!disposed) {
                refreshError = '';
                render();
            }
        } catch (error) {
            if (!disposed) {
                refreshError = error.message;
                render();
            }
        } finally {
            reading = false;
        }
    };
    const mutate = async (action) => {
        if (busy || disposed || !canManage()) return;
        busy = true;
        message = '';
        refreshError = '';
        render();
        try {
            await action();
        } catch (error) {
            if (!disposed) message = error.message;
        } finally {
            busy = false;
            if (!disposed) render();
        }
    };
    bind(channelInput, 'input', () => {
        draftStarted = true;
        message = '';
        const pasted = channelInput.value.trim().match(/^(?:(?:https?:\/\/)?(?:www\.)?twitch\.tv\/|[@#])([a-z0-9_]{1,25})\/?(?:[?#].*)?$/i);
        if (pasted) channelInput.value = pasted[1];
        const binding = selected();
        if (binding && mine(binding)) cooldownInput.value = binding.cooldownSeconds;
        render();
    });
    bind(cooldownInput, 'input', () => {
        draftStarted = true;
        message = '';
        render();
    });
    bind($('twitch-connect'), 'click', () => {
        const channel = channelName(), cooldown = cooldownInput.valueAsNumber;
        if (!/^[a-z0-9_]{1,25}$/.test(channel)) {
            message = 'Введите имя канала или ссылку на канал Twitch.';
            render();
            return;
        }
        if (!Number.isInteger(cooldown) || cooldown < 0 || cooldown > 86400) {
            message = 'КД: целое число от 0 до 86400 секунд.';
            render();
            return;
        }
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
    bind($('twitch-refresh'), 'click', () => {
        message = '';
        refreshError = '';
        void refresh();
    });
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
        $('twitch-connect').disabled = busy || !allowed || Boolean(foreign);
        $('twitch-disconnect').disabled = busy || !allowed || !binding || Boolean(foreign);
        $('twitch-refresh').disabled = busy || !ready;
        channelInput.disabled = busy;
        cooldownInput.disabled = busy || Boolean(foreign);
        const status = $('twitch-status');
        if (!ready) {
            status.textContent = 'Нет связи с игровым сервером';
        } else if (foreign) {
            status.textContent = `Этот канал уже подключил игрок ${binding.owner}. Введите свой канал.`;
        } else if (binding) {
            status.textContent = STATUS[binding.status] ?? binding.status;
        } else {
            status.textContent = 'Канал не подключён';
        }
        const hint = message || refreshError || (binding && !foreign ? REASON[binding.reason] : '');
        $('twitch-message').textContent = hint ?? '';
        $('twitch-message').hidden = !hint;
        if (becameReady) void refresh();
    }
    const unsubscribe = config.subscribe((reason) => {
        if (reason === 'twitch') refreshError = '';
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
