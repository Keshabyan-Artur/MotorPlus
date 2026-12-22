import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator, FlatList, Pressable, RefreshControl, ScrollView,
  StatusBar, StyleSheet, Text, TextInput, View,
} from 'react-native';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';
import demoData from './data.json';
import OrderCard, { money, palette as c, Status } from './components/OrderCard';
import { request } from './api';
import ReceptionForm from './ReceptionForm';

const roles = { manager: 'Руководитель', mechanic: 'Механик', receptionist: 'Мастер-приёмщик' };
const terminal = ['Выполнен', 'Закрыт', 'Отменён'];
const filters = ['Все', 'Активные', 'Завершённые'];
const demoOrders = demoData.map(order => ({
  id: order.id, request_text: order.title, make: order.car, client: order.client,
  status: order.completed ? 'Выполнен' : 'Принят', estimate: `${order.estimatedHours} ч`,
}));

function Action({ title, onPress, quiet = false, disabled = false }) {
  return <Pressable accessibilityRole="button" disabled={disabled} onPress={onPress}
    style={({ pressed }) => [s.action, quiet && s.quiet, (pressed || disabled) && s.dim]}>
    <Text style={s.actionText}>{title}</Text>
  </Pressable>;
}

function Notice({ value }) {
  return value ? <Text accessibilityLiveRegion="polite" style={s.error}>{value}</Text> : null;
}

function MotorPlus() {
  const [session, setSession] = useState(null);
  const [demo, setDemo] = useState(false);
  const [login, setLogin] = useState('');
  const [password, setPassword] = useState('');
  const [orders, setOrders] = useState([]);
  const [stats, setStats] = useState(null);
  const [detail, setDetail] = useState(null);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState('Все');
  const [sort, setSort] = useState('Новые');
  const [receptionForm, setReceptionForm] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const generation = useRef(0);

  const run = useCallback(async (action) => {
    const current = ++generation.current;
    setError('');
    setBusy(true);
    try {
      const result = await action();
      return current === generation.current ? result : null;
    } catch (problem) {
      if (current === generation.current) {
        setError(problem.message);
        if (problem.status === 401 && session) {
          setSession(null);
          setDetail(null);
          setOrders([]);
          setStats(null);
        }
      }
      return null;
    } finally {
      if (current === generation.current) setBusy(false);
    }
  }, [session]);

  const load = useCallback(async () => {
    if (!session) return;
    if (session.role === 'manager') {
      const result = await run(() => request('/statistics', session));
      if (result) setStats(result);
    } else {
      const result = await run(() => request('/orders', session));
      if (result) setOrders(result.orders);
    }
  }, [run, session]);

  useEffect(() => { load(); }, [load]);

  async function signIn() {
    if (!login.trim() || !password) {
      setError('Введите логин и пароль сотрудника.');
      return;
    }
    const result = await run(() => request('/session', { data: { login: login.trim(), password } }));
    if (result) {
      setPassword('');
      setSession(result);
    }
  }

  function signOut() {
    if (session) request('/session/logout', { token: session.token, data: {} }).catch(() => {});
    generation.current += 1;
    setBusy(false);
    setSession(null);
    setDemo(false);
    setDetail(null);
    setReceptionForm(false);
    setOrders([]);
    setStats(null);
    setQuery('');
    setFilter('Все');
    setError('');
  }

  async function openOrder(order) {
    const result = await run(() => request(`/orders/${order.id}`, session));
    if (result) { setDetail(result); setConfirmDelete(false); }
  }

  async function deleteOrder() {
    const id = detail.order.id;
    const result = await run(async () => {
      await request(`/orders/${id}/delete`, { token: session.token, data: {} });
      return true;
    });
    if (result) {
      setOrders(rows => rows.filter(row => row.id !== id));
      setDetail(null);
      setConfirmDelete(false);
    }
  }

  async function changeStatus(status) {
    const result = await run(() => request(`/orders/${detail.order.id}/status`, {
      token: session.token, data: { status },
    }));
    if (result) {
      setDetail(result);
      setOrders(rows => rows.map(row => row.id === result.order.id ? result.order : row));
    }
  }

  const all = demo ? demoOrders : orders;
  const needle = query.trim().toLocaleLowerCase('ru').replace(/\s/g, '');
  const matching = all.filter(order => {
    const name = order.client || [order.last_name, order.first_name].filter(Boolean).join(' ');
    const searchable = `${order.id} ${order.registration_number || ''} ${name}`
      .toLocaleLowerCase('ru').replace(/\s/g, '');
    const completed = terminal.includes(order.status);
    return searchable.includes(needle) &&
      (filter === 'Все' || (filter === 'Активные' ? !completed : completed));
  }).sort((a, b) => {
    if (sort === 'Старые') return a.id - b.id;
    if (sort === 'Дороже') return (b.total_cents || 0) - (a.total_cents || 0) || b.id - a.id;
    if (sort === 'Статус') return a.status.localeCompare(b.status, 'ru') || b.id - a.id;
    return b.id - a.id;
  });

  return <SafeAreaView style={s.safe}>
    <StatusBar barStyle="dark-content" />
    <View style={s.shell}>
      <View style={s.brandRow}>
        <View style={s.logo}><Text style={s.logoText}>M+</Text></View>
        <View style={s.brandCopy}>
          <Text style={s.brand}>MOTORPLUS</Text>
          <Text style={s.brandSub}>{demo ? 'Демонстрационные данные' :
            session ? roles[session.role] : 'AUTO SERVICE'}</Text>
        </View>
        {(session || demo) && <Action title="Выйти" onPress={signOut} quiet />}
      </View>
      {receptionForm ? <ReceptionForm session={session} order={detail?.order}
        close={() => setReceptionForm(false)} saved={async () => {
          if (detail) await openOrder(detail.order);
          else await load();
        }} /> : !session && !demo ? (
        <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={s.body}>
          <View style={s.loginCard}>
            <Text style={s.heading}>Вход сотрудника</Text>
            <Text style={s.lead}>Войдите с учётной записью из настольного MotorPlus.</Text>
            <Text style={s.label}>Логин</Text>
            <TextInput accessibilityLabel="Логин" value={login} onChangeText={setLogin} style={s.input}
              autoCorrect={false} autoCapitalize="none" autoComplete="username" />
            <Text style={s.label}>Пароль</Text>
            <TextInput accessibilityLabel="Пароль" value={password} onChangeText={setPassword} style={s.input}
              secureTextEntry autoComplete="current-password" onSubmitEditing={signIn} />
            <Notice value={error} />
            <Action title={busy ? 'Входим…' : 'Войти'} disabled={busy} onPress={signIn} />
            <Action title="Открыть демо" quiet disabled={busy} onPress={() => {
              setPassword(''); setError(''); setDemo(true);
            }} />
          </View>
        </ScrollView>
      ) : detail ? (
        <ScrollView contentContainerStyle={s.body}>
          <Action title="‹ К заказам" quiet onPress={() => { setDetail(null); setError(''); load(); }} />
          <View style={s.hero}>
            <Status value={detail.order.status} />
            <Text style={s.heroTitle}>Заказ № {detail.order.id}</Text>
            <Text style={s.heroLead}>{detail.order.make} {detail.order.model} · {detail.order.registration_number}</Text>
          </View>
          <View style={s.panel}>
            <Text style={s.section}>Обращение</Text>
            <Text style={s.copy}>{detail.order.request_text}</Text>
            <Text style={s.lead}>{detail.order.received_on} · {detail.order.mileage_km} км</Text>
            <Text style={s.lead}>Механик: {detail.order.mechanic || 'не назначен'}</Text>
          </View>
          <View style={s.panel}>
            <Text style={s.section}>Работы</Text>
            {detail.items.length ? detail.items.map(item => (
              <View key={item.id} style={s.work}>
                <Text style={s.workName}>{item.name} × {item.quantity}</Text>
                <Text style={s.label}>{money(item.amount_cents)}</Text>
              </View>
            )) : <Text style={s.lead}>Работы ещё не добавлены.</Text>}
            <Text style={s.total}>Итого {money(detail.order.total_cents)}</Text>
          </View>
          <Notice value={error} />
          {session.role === 'receptionist' && ['Принят', 'В работе'].includes(detail.order.status) &&
            <Action title="Работы и назначение механика" onPress={() => setReceptionForm(true)} />}
          {session.role === 'receptionist' && (confirmDelete ? <View style={s.panel}>
            <Text style={s.copy}>Удалить заказ и все его позиции? Отменить удаление нельзя.</Text>
            <Action title="Подтвердить удаление" disabled={busy} onPress={deleteOrder} />
            <Action title="Отмена" quiet onPress={() => setConfirmDelete(false)} />
          </View> : <Action title="Удалить заказ-наряд" quiet onPress={() => setConfirmDelete(true)} />)}
          {detail.nextStatuses.map(status => <Action key={status} title={`Установить «${status}»`}
            disabled={busy} onPress={() => changeStatus(status)} />)}
        </ScrollView>
      ) : session?.role === 'manager' ? (
        <ScrollView contentContainerStyle={s.body}
          refreshControl={<RefreshControl refreshing={busy} onRefresh={load} />}>
          <View style={s.hero}>
            <Text style={s.heroTitle}>Статистика</Text>
            <Text style={s.heroLead}>Закрытые заказ-наряды за всё время</Text>
          </View>
          <Notice value={error} />
          {stats && <View style={s.metrics}>
            {[
              ['Закрыто', String(stats.count)], ['Средняя', money(stats.average)],
              ['Минимум', money(stats.minimum)], ['Максимум', money(stats.maximum)],
            ].map(([label, value]) => <View key={label} style={s.metric}>
              <Text style={s.metricLabel}>{label}</Text><Text style={s.metricValue}>{value}</Text>
            </View>)}
          </View>}
          <Action title="Обновить" disabled={busy} quiet onPress={load} />
        </ScrollView>
      ) : (
        <FlatList data={matching} keyExtractor={item => String(item.id)}
          keyboardShouldPersistTaps="handled"
          renderItem={({ item }) => <OrderCard order={item} onPress={demo || busy ? undefined : () => openOrder(item)} />}
          contentContainerStyle={s.body}
          refreshControl={demo ? undefined : <RefreshControl refreshing={busy} onRefresh={load} />}
          ListHeaderComponent={<>
            <View style={s.hero}>
              <Text style={s.heroTitle}>{session?.role === 'mechanic' ? 'Мои заказы' : 'Заказы сервиса'}</Text>
              <Text style={s.heroLead}>Всего {all.length}     Активных {all.filter(o => !terminal.includes(o.status)).length}</Text>
            </View>
            <Notice value={error} />
            {session?.role === 'receptionist' &&
              <Action title="Создать заказ-наряд" onPress={() => setReceptionForm(true)} />}
            <View style={s.filters}>{['Новые', 'Старые', 'Дороже', 'Статус'].map(label =>
              <Pressable key={label} accessibilityRole="button" onPress={() => setSort(label)}
                style={[s.filter, sort === label && s.selectedFilter]}>
                <Text style={[s.filterText, sort === label && s.selectedText]}>{label}</Text>
              </Pressable>)}</View>
            <TextInput accessibilityLabel="Поиск заказов" value={query} onChangeText={setQuery}
              placeholder="Номер, госномер или фамилия" placeholderTextColor={c.muted} style={s.input} />
            <View style={s.filters}>{filters.map(label => (
              <Pressable accessibilityRole="button" accessibilityState={{ selected: filter === label }}
                key={label} onPress={() => setFilter(label)}
                style={[s.filter, filter === label && s.selectedFilter]}>
                <Text style={[s.filterText, filter === label && s.selectedText]}>{label}</Text>
              </Pressable>
            ))}</View>
          </>}
          ListEmptyComponent={busy ? <ActivityIndicator /> : <View style={s.panel}>
            <Text style={s.section}>{query || filter !== 'Все' ? 'Ничего не найдено' : 'Заказов пока нет'}</Text>
            <Text style={s.lead}>{query || filter !== 'Все' ? 'Измените запрос или фильтр.' : 'Обновите список после оформления заказа на компьютере.'}</Text>
          </View>}
        />
      )}
    </View>
  </SafeAreaView>;
}

export default function App() {
  return <SafeAreaProvider><MotorPlus /></SafeAreaProvider>;
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: c.canvas },
  shell: { flex: 1, width: '100%', maxWidth: 620, alignSelf: 'center' },
  body: { paddingHorizontal: 16, paddingTop: 6, paddingBottom: 24 },
  brandRow: { flexDirection: 'row', alignItems: 'center', gap: 10, marginHorizontal: 16, paddingVertical: 12 },
  logo: { width: 43, height: 43, borderRadius: 11, backgroundColor: c.amber, alignItems: 'center', justifyContent: 'center' },
  logoText: { color: c.navy, fontSize: 18, fontWeight: '900' },
  brandCopy: { flex: 1 },
  brand: { color: c.navy, fontWeight: '900', letterSpacing: 1.4 },
  brandSub: { color: c.muted, fontSize: 11, marginTop: 2 },
  loginCard: { backgroundColor: c.white, borderRadius: 19, padding: 22, borderWidth: 1, borderColor: c.line },
  heading: { color: c.navy, fontWeight: '800', fontSize: 26 },
  lead: { color: c.muted, fontSize: 14, lineHeight: 20, marginVertical: 5 },
  label: { color: c.ink, fontSize: 14, fontWeight: '700', marginBottom: 4 },
  input: { color: c.ink, backgroundColor: c.white, paddingHorizontal: 13, minHeight: 48, borderRadius: 11,
    borderWidth: 1, borderColor: '#B9C9DB', marginBottom: 10, fontSize: 16 },
  action: { backgroundColor: c.amber, minHeight: 44, paddingHorizontal: 13, paddingVertical: 9,
    justifyContent: 'center', borderRadius: 10, marginVertical: 3 },
  actionText: { color: c.navy, fontWeight: '800', textAlign: 'center' },
  quiet: { backgroundColor: '#DFE8F4' },
  dim: { opacity: 0.55 },
  hero: { backgroundColor: c.navy, padding: 19, borderRadius: 17, alignItems: 'flex-start', marginBottom: 12, marginTop: 4 },
  heroTitle: { color: c.white, fontWeight: '800', fontSize: 27 },
  heroLead: { color: '#CBD8E8', marginTop: 6, fontSize: 13 },
  filters: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginBottom: 12 },
  filter: { paddingHorizontal: 11, paddingVertical: 8, minHeight: 38, justifyContent: 'center', borderRadius: 11, backgroundColor: '#DEE7F2' },
  selectedFilter: { backgroundColor: c.navy },
  filterText: { color: c.blue, fontWeight: '700', fontSize: 12 },
  selectedText: { color: c.white },
  panel: { backgroundColor: c.white, marginBottom: 10, padding: 16, borderRadius: 15, borderWidth: 1, borderColor: c.line },
  section: { color: c.ink, fontSize: 17, fontWeight: '800' },
  copy: { color: c.ink, marginTop: 6, fontSize: 15 },
  work: { flexDirection: 'row', justifyContent: 'space-between', gap: 8, paddingVertical: 9, borderBottomWidth: 1, borderColor: c.line },
  workName: { flex: 1, color: c.ink },
  total: { color: c.navy, marginTop: 10, fontSize: 17, fontWeight: '800', textAlign: 'right' },
  metrics: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 10 },
  metric: { backgroundColor: c.white, width: '48%', borderRadius: 13, padding: 12, borderWidth: 1, borderColor: c.line },
  metricLabel: { color: c.muted },
  metricValue: { color: c.navy, marginTop: 4, fontWeight: '800', fontSize: 19 },
  error: { borderRadius: 9, padding: 10, backgroundColor: '#FCE4E7', color: '#852C3F', marginBottom: 9 },
});
