import React from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

export const palette = {
  navy: '#10233C', blue: '#233E5D', amber: '#FFCA72', ink: '#15263D',
  muted: '#4C6077', line: '#DCE5EF', canvas: '#EDF2F7', white: '#FFFFFF',
};

const tones = {
  'Принят': ['#DFEAFA', '#284B7C'],
  'В работе': ['#FFF0D1', '#74450A'],
  'Выполнен': ['#DDF4E6', '#205D3F'],
  'Закрыт': ['#E4EAF1', '#41546A'],
  'Отменён': ['#FCE4E7', '#852C3F'],
};

export function money(value) {
  if (value == null) return '—';
  const whole = Math.floor(value / 100).toLocaleString('ru-RU');
  return `${whole},${String(value % 100).padStart(2, '0')} ₽`;
}

export function Status({ value }) {
  const [backgroundColor, color] = tones[value] || tones['Принят'];
  return <Text style={[s.badge, { backgroundColor, color }]}>{value}</Text>;
}

export default function OrderCard({ order, onPress }) {
  const content = <>
    <View style={s.row}>
      <Text style={s.number}>Заказ № {order.id}</Text>
      <Status value={order.status} />
    </View>
    <Text style={s.title} numberOfLines={2}>{order.request_text}</Text>
    <Text style={s.car}>{order.make} {order.model}</Text>
    <Text style={s.meta}>{[order.registration_number, order.received_on].filter(Boolean).join('  ·  ')}</Text>
    {order.client && <Text style={s.meta}>{order.client}</Text>}
    <View style={s.footer}>
      <Text style={s.amount}>{order.total_cents == null ? order.estimate : money(order.total_cents)}</Text>
      {onPress && <Text style={s.open}>Открыть ›</Text>}
    </View>
  </>;
  if (!onPress) return <View style={s.card}>{content}</View>;
  return <Pressable accessibilityRole="button" onPress={onPress}
    style={({ pressed }) => [s.card, pressed && s.pressed]}>{content}</Pressable>;
}

const s = StyleSheet.create({
  card: { backgroundColor: palette.white, padding: 17, borderRadius: 16, marginBottom: 10, borderWidth: 1, borderColor: palette.line },
  pressed: { opacity: 0.75 },
  row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 8 },
  number: { color: palette.muted, fontSize: 13, fontWeight: '700' },
  badge: { fontSize: 12, fontWeight: '700', overflow: 'hidden', paddingHorizontal: 10, paddingVertical: 5, borderRadius: 12 },
  title: { color: palette.ink, fontSize: 17, lineHeight: 23, fontWeight: '800', marginTop: 10, marginBottom: 7 },
  car: { color: palette.ink, fontWeight: '700' },
  meta: { color: palette.muted, fontSize: 13, marginTop: 3 },
  footer: { flexDirection: 'row', justifyContent: 'space-between', marginTop: 12, paddingTop: 10, borderTopWidth: 1, borderColor: palette.line },
  amount: { color: palette.ink, fontWeight: '800' },
  open: { color: '#31558A', fontWeight: '700' },
});
