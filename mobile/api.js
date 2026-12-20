const base = (process.env.EXPO_PUBLIC_API_URL || 'http://127.0.0.1:8765').replace(/\/+$/, '');

export async function request(path, { token, data } = {}) {
  const headers = { Accept: 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (data) headers['Content-Type'] = 'application/json';

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 8000);
  let response;
  try {
    response = await fetch(`${base}/api${path}`, {
      method: data ? 'POST' : 'GET',
      headers,
      body: data ? JSON.stringify(data) : undefined,
      signal: controller.signal,
    });
  } catch {
    throw new Error('Сервер MotorPlus недоступен. Проверьте запуск API и адрес подключения.');
  } finally {
    clearTimeout(timeout);
  }
  if (response.status === 204) return null;
  const result = await response.json();
  if (!response.ok) {
    const error = new Error(result.error || 'Запрос не выполнен.');
    error.status = response.status;
    throw error;
  }
  return result;
}
