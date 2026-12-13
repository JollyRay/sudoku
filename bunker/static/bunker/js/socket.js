/** WebSocket v1 transport. Mutations are never replayed after a disconnect. */
function requestId() {
    if (crypto.randomUUID) return crypto.randomUUID();
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64;
    bytes[8] = (bytes[8] & 63) | 128;
    const hex = Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('');
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export class BunkerSocket {
    constructor(code, {onState, onStatus, onError, onAck = () => {}}) {
        this.code = code;
        this.callbacks = {onState, onStatus, onError, onAck};
        this.snapshot = null;
        this.ws = null;
        this.pending = null;
        this.synchronized = false;
        this.terminal = false;
        this.stopped = false;
        this.attempt = 0;
        this.timers = {};
    }

    get ready() {
        return this.ws?.readyState === WebSocket.OPEN && this.synchronized && !this.terminal;
    }

    clearTimer(name) {
        clearTimeout(this.timers[name]);
        clearInterval(this.timers[name]);
        delete this.timers[name];
    }

    clearTimers() {
        Object.keys(this.timers).forEach(name => this.clearTimer(name));
    }

    status(state, detail = '') {
        this.callbacks.onStatus(state, detail);
    }

    connect() {
        if (this.terminal) return;
        this.stopped = false;
        this.abandonPending();
        this.clearTimers();
        const previous = this.ws;
        this.ws = null;
        if (previous) previous.close();
        this.synchronized = false;
        this.status('connecting', 'Получаем актуальное состояние лобби…');
        const scheme = location.protocol === 'https:' ? 'wss:' : 'ws:';
        const socket = new WebSocket(`${scheme}//${location.host}/ws/bunker/${encodeURIComponent(this.code)}/`);
        this.ws = socket;
        socket.onopen = () => {
            if (this.ws !== socket) return;
            this.requestState();
            this.timers.heartbeat = setInterval(() => {
                if (socket.readyState !== WebSocket.OPEN) return;
                socket.send(JSON.stringify({version: 1, type: 'room.ping', request_id: requestId(), payload: {}}));
                this.clearTimer('pong');
                this.timers.pong = setTimeout(() => socket.close(), 10000);
            }, 25000);
        };
        socket.onmessage = event => {
            if (this.ws !== socket) return;
            this.receive(event.data);
        };
        socket.onclose = event => {
            if (this.ws !== socket) return;
            this.synchronized = false;
            this.clearTimers();
            if (this.stopped || this.terminal) return;
            this.abandonPending();
            if ([4403, 4404, 1009].includes(event.code)) {
                this.halt(event.code === 4404 ? 'Комната больше не существует. Войдите заново.' : 'Войдите в лобби заново, чтобы продолжить.');
                return;
            }
            const delay = Math.min(1000 * (2 ** this.attempt++), 15000);
            this.status('offline', `Связь прервана. Повторное подключение через ${delay / 1000} сек. Действия временно недоступны.`);
            this.timers.reconnect = setTimeout(() => this.connect(), delay);
        };
        // Close handles retries; an error event intentionally sends no duplicate message.
        socket.onerror = () => {};
    }

    requestState() {
        const socket = this.ws;
        if (socket?.readyState !== WebSocket.OPEN || this.timers.initial) return;
        this.synchronized = false;
        this.status(this.snapshot ? 'syncing' : 'connecting', 'Получаем актуальное состояние лобби…');
        this.timers.initial = setTimeout(() => socket.close(), 12000);
        socket.send(JSON.stringify({version: 1, type: 'room.get', request_id: requestId(), payload: {}}));
    }

    receive(raw) {
        if (this.terminal || this.stopped) return;
        let message;
        try {
            message = JSON.parse(raw);
            if (message.version !== 1) throw new Error('Unsupported version');
        } catch {
            this.halt('Не удалось прочитать ответ сервера. Обновите страницу или войдите заново.');
            return;
        }
        if (message.type === 'room.pong') {
            this.clearTimer('pong');
            if (this.snapshot && message.revision > this.snapshot.revision) this.requestState();
        } else if (message.type === 'room.state') {
            if (this.snapshot && message.payload.instance_id !== this.snapshot.payload.instance_id) {
                this.halt('Под этим кодом уже другая комната. Войдите заново.');
                return;
            }
            if (this.snapshot && message.revision < this.snapshot.revision) return;
            this.snapshot = message;
            this.synchronized = true;
            this.attempt = 0;
            this.clearTimer('initial');
            this.callbacks.onState(message);
            this.finishPending();
            this.status('ready');
        } else if (message.type === 'command.ok') {
            if (message.request_id === this.pending?.id) {
                this.pending.ack = message;
                this.finishPending();
            }
        } else if (message.type === 'command.error') {
            const error = message.error;
            if (message.request_id === this.pending?.id) {
                this.pending = null;
                this.clearTimer('command');
            }
            this.callbacks.onError(error);
            if (error.code === 'ROOM_EXPIRED' || (!this.snapshot && ['NICK_TAKEN', 'NO_CANDIDATES', 'FORBIDDEN'].includes(error.code))) {
                this.halt(error.message);
            } else if (['REVISION_CONFLICT', 'CONFLICT', 'REQUEST_ID_REUSED'].includes(error.code)) {
                this.requestState();
            } else {
                this.status(this.ready ? 'ready' : 'connecting');
            }
        }
    }

    mutate(type, payload) {
        if (!this.ready || this.pending) return false;
        const id = requestId();
        const message = JSON.stringify({version: 1, type, request_id: id, expected_revision: this.snapshot.revision, payload});
        if (new TextEncoder().encode(message).length > 16384) {
            this.callbacks.onError({code: 'MESSAGE_TOO_LARGE', message: 'Текст слишком длинный для отправки. Сократите значение.'});
            return false;
        }
        this.pending = {id, type, payload, ack: null};
        try {
            this.ws.send(message);
        } catch {
            this.abandonPending();
            this.synchronized = false;
            this.ws.close();
            return false;
        }
        this.timers.command = setTimeout(() => {
            this.abandonPending();
            this.synchronized = false;
            this.ws.close();
        }, 12000);
        this.status('ready');
        return true;
    }

    finishPending() {
        if (!this.pending?.ack || this.snapshot.revision < this.pending.ack.revision) return;
        const completed = this.pending;
        this.pending = null;
        this.clearTimer('command');
        this.callbacks.onAck(completed);
        this.status('ready');
    }

    abandonPending() {
        if (!this.pending) return;
        const saved = Boolean(this.pending.ack);
        this.pending = null;
        this.clearTimer('command');
        this.callbacks.onError({
            code: 'CONNECTION_LOST',
            message: saved ? 'Действие сохранено. Проверьте обновлённую таблицу после восстановления связи.'
                : 'Не удалось подтвердить результат действия. После подключения проверьте таблицу, прежде чем повторять его.',
        });
    }

    halt(detail) {
        this.terminal = true;
        this.synchronized = false;
        this.pending = null;
        this.clearTimers();
        this.status('ended', detail);
        this.ws?.close();
    }

    offline() {
        if (this.terminal || this.stopped) return;
        this.synchronized = false;
        this.abandonPending();
        this.clearTimers();
        const previous = this.ws;
        this.ws = null;
        previous?.close();
        this.status('offline', 'Нет подключения к сети. Когда связь восстановится, лобби подключится автоматически.');
    }

    suspend() {
        this.stopped = true;
        this.synchronized = false;
        this.abandonPending();
        this.clearTimers();
        const previous = this.ws;
        this.ws = null;
        previous?.close();
    }
}
