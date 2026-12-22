import React, { useEffect, useState } from 'react';
import { ScrollView, Text, TextInput, Pressable, StyleSheet } from 'react-native';
import { request } from './api';

export default function ReceptionForm({ session, order, close, saved }) {
  const [catalog, setCatalog] = useState(null);
  const [values, setValues] = useState({ mileage: '', request_text: '', vehicle_id: '',
    received_on: new Date().toLocaleDateString('sv-SE'), service_id: '', mechanic_id: '', quantity: '1' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => { request('/reception', session).then(setCatalog).catch(e => setError(e.message)); }, [session]);
  const field = (name, label) => <React.Fragment key={name}>
    <Text style={s.label}>{label}</Text>
    <TextInput accessibilityLabel={label} style={s.input} value={values[name]}
      onChangeText={value => setValues(old => ({ ...old, [name]: value }))} />
  </React.Fragment>;
  async function submit(kind) {
    setBusy(true); setError('');
    try {
      const path = order ? `/orders/${order.id}/${kind}` : '/orders';
      await request(path, { token: session.token, data: values });
      await saved();
      close();
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  const button = (label, action) => <Pressable disabled={busy} onPress={action} style={s.button}><Text>{label}</Text></Pressable>;
  const choices = (name, rows, label) => rows.map(row => <Pressable key={row.id}
    onPress={() => setValues(old => ({...old, [name]: String(row.id)}))}
    style={[s.choice, values[name] === String(row.id) && s.selected]}><Text>{label(row)}</Text></Pressable>);
  return <ScrollView contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
    {button('‹ Назад', close)}
    <Text style={s.title}>{order ? `Работы и механик · № ${order.id}` : 'Приём автомобиля'}</Text>
    {error ? <Text style={s.error}>{error}</Text> : null}
    {catalog && (order ? <>
      <Text style={s.label}>Назначить механика</Text>
      {choices('mechanic_id', catalog.mechanics, m => m.full_name)}
      {button('Назначить', () => submit('mechanic'))}
      <Text style={s.label}>Добавить работу</Text>
      {choices('service_id', catalog.services, item => item.name)}
      {field('quantity', 'Количество')}
      {button('Добавить работу', () => submit('items'))}
    </> : <>
      <Text style={s.label}>Выберите автомобиль</Text>
      {choices('vehicle_id', catalog.vehicles, v => `${v.registration_number} · ${v.make} ${v.model} · ${v.owner}`)}
      {field('received_on', 'Дата приёма (ГГГГ-ММ-ДД)')}
      {field('mileage', 'Пробег, км')}
      {field('request_text', 'Причина обращения')}
      {button('Создать заказ', () => submit())}
    </>)}
  </ScrollView>;
}
const s = StyleSheet.create({
  body:{padding:16}, title:{fontSize:23,fontWeight:'800',color:'#10233C',marginVertical:14},
  label:{fontWeight:'700',marginVertical:8}, input:{backgroundColor:'white',borderWidth:1,borderColor:'#B9C9DB',padding:12,borderRadius:10,fontSize:16},
  button:{backgroundColor:'#FFCA72',padding:14,borderRadius:10,marginVertical:8,alignItems:'center'},
  choice:{backgroundColor:'white',padding:12,borderRadius:9,marginVertical:4,borderWidth:2,borderColor:'white'},
  selected:{borderColor:'#31558A'},error:{color:'#852C3F',padding:10}
});
