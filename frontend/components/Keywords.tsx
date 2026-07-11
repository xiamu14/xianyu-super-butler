import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Item, ShippingRule } from '../types';
import { deleteShippingRule, getCards, getItems, getShippingRules, updateShippingRule } from '../services/api';
import { Edit2, Plus, Power, PowerOff, RefreshCw, Save, Sparkles, Trash2, Truck, X } from 'lucide-react';

interface DeliveryRuleForm {
  itemId: string;
  cardId: string;
  description: string;
  enabled: boolean;
}

const emptyForm: DeliveryRuleForm = {
  itemId: '',
  cardId: '',
  description: '',
  enabled: true,
};

const Keywords: React.FC = () => {
  const [shippingRules, setShippingRules] = useState<ShippingRule[]>([]);
  const [cards, setCards] = useState<any[]>([]);
  const [items, setItems] = useState<Item[]>([]);
  const [loading, setLoading] = useState(false);
  const [showModal, setShowModal] = useState(false);
  const [editingRule, setEditingRule] = useState<ShippingRule | null>(null);
  const [form, setForm] = useState<DeliveryRuleForm>(emptyForm);

  const load = async () => {
    setLoading(true);
    try {
      const [rules, cardList, itemList] = await Promise.all([getShippingRules(), getCards(), getItems()]);
      setShippingRules(rules);
      setCards(cardList);
      setItems(itemList);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const openCreate = () => {
    setEditingRule(null);
    setForm(emptyForm);
    setShowModal(true);
  };

  const openEdit = (rule: ShippingRule) => {
    setEditingRule(rule);
    setForm({
      itemId: rule.item_keyword,
      cardId: String(rule.card_group_id || ''),
      description: rule.name || '',
      enabled: rule.enabled,
    });
    setShowModal(true);
  };

  const saveRule = async () => {
    if (!form.itemId.trim()) {
      alert('请填写商品ID');
      return;
    }
    if (!form.cardId) {
      alert('请选择卡券');
      return;
    }

    await updateShippingRule({
      id: editingRule?.id,
      item_keyword: form.itemId.trim(),
      card_group_id: Number(form.cardId),
      name: form.description.trim(),
      priority: 1,
      enabled: form.enabled,
    });
    setShowModal(false);
    await load();
  };

  const toggleRule = async (rule: ShippingRule) => {
    await updateShippingRule({ ...rule, enabled: !rule.enabled });
    await load();
  };

  const removeRule = async (id: string) => {
    if (!confirm('确认删除该发货规则吗？')) return;
    await deleteShippingRule(id);
    await load();
  };

  const findItem = (itemId: string) => items.find((item) => String(item.item_id) === String(itemId));
  const usedItemIds = new Set(
    shippingRules
      .filter((rule) => !editingRule || rule.id !== editingRule.id)
      .map((rule) => String(rule.item_keyword))
  );
  const availableItems = items.filter((item) => !usedItemIds.has(String(item.item_id)));

  return (
    <div className="space-y-6 animate-fade-in">
      <div className="flex items-end justify-between gap-4">
        <div>
          <h2 className="text-4xl font-extrabold text-gray-900 tracking-tight">发货规则</h2>
          <p className="text-gray-500 mt-2 font-medium">按商品ID精确关联卡券，自动发货不再使用关键词匹配。</p>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={load}
            className="h-12 w-12 rounded-2xl bg-white shadow-lg flex items-center justify-center hover:bg-gray-50 transition-colors"
            title="刷新"
          >
            <RefreshCw className={`w-5 h-5 text-gray-600 ${loading ? 'animate-spin' : ''}`} />
          </button>
          <button
            onClick={openCreate}
            className="h-12 px-5 rounded-2xl font-bold bg-gradient-to-r from-[#FFE815] to-[#FFD700] text-gray-900 shadow-xl flex items-center gap-2 hover:scale-105 transition-transform"
          >
            <Plus className="w-5 h-5" />
            新增规则
          </button>
        </div>
      </div>

      <div className="bg-white rounded-3xl shadow-xl p-5 flex items-center gap-4">
        <div className="w-12 h-12 rounded-2xl bg-blue-500 flex items-center justify-center">
          <Truck className="w-6 h-6 text-white" />
        </div>
        <div>
          <div className="text-sm text-gray-500 font-bold">当前规则</div>
          <div className="text-2xl font-black text-gray-900">{shippingRules.length}</div>
        </div>
      </div>

      <div className="space-y-4">
        {shippingRules.map((rule) => {
          const item = findItem(rule.item_keyword);
          const itemTitle = item?.item_title || '未知商品';

          return (
          <div
            key={rule.id}
            className={`relative bg-gradient-to-br ${rule.enabled ? 'from-white to-blue-50/30' : 'from-gray-100 to-gray-50'} rounded-3xl p-6 shadow-lg border-2 ${rule.enabled ? 'border-transparent' : 'border-gray-200'}`}
          >
            <div className="flex items-center gap-6">
              <div className={`w-20 h-20 rounded-2xl overflow-hidden flex items-center justify-center shadow-lg ${rule.enabled ? 'bg-blue-50' : 'bg-gray-200'}`}>
                {item?.item_image ? (
                  <img src={item.item_image} alt="" className="w-full h-full object-cover" />
                ) : (
                  <Truck className={`w-8 h-8 ${rule.enabled ? 'text-blue-500' : 'text-gray-400'}`} />
                )}
              </div>

              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-3 mb-3">
                  <h3 className="text-xl font-black text-gray-900 line-clamp-2">{itemTitle}</h3>
                  <span className={`px-3 py-1.5 rounded-xl text-xs font-bold shadow-md ${rule.enabled ? 'bg-green-500 text-white' : 'bg-gray-400 text-white'}`}>
                    {rule.enabled ? '已启用' : '已禁用'}
                  </span>
                </div>
                <p className="text-gray-600 bg-white/70 rounded-2xl px-4 py-3 border border-gray-100">
                  卡券：{rule.card_group_name || `ID: ${rule.card_group_id}`}
                  <span className="mx-2 text-gray-300">|</span>
                  商品ID：{rule.item_keyword}
                </p>
              </div>

              <div className="flex gap-2">
                <button
                  onClick={() => toggleRule(rule)}
                  className={`p-3.5 rounded-2xl transition-all shadow-md ${rule.enabled ? 'bg-amber-50 text-amber-600' : 'bg-green-50 text-green-600'}`}
                  title={rule.enabled ? '禁用' : '启用'}
                >
                  {rule.enabled ? <PowerOff className="w-5 h-5" /> : <Power className="w-5 h-5" />}
                </button>
                <button
                  onClick={() => openEdit(rule)}
                  className="p-3.5 bg-amber-50 text-amber-600 rounded-2xl shadow-md"
                  title="编辑"
                >
                  <Edit2 className="w-5 h-5" />
                </button>
                <button
                  onClick={() => removeRule(rule.id)}
                  className="p-3.5 bg-red-50 text-red-500 rounded-2xl shadow-md"
                  title="删除"
                >
                  <Trash2 className="w-5 h-5" />
                </button>
              </div>
            </div>
          </div>
          );
        })}

        {!loading && shippingRules.length === 0 && (
          <div className="py-24 text-center bg-gradient-to-br from-white to-gray-50 rounded-[2.5rem] border-2 border-dashed border-gray-300 shadow-xl">
            <div className="w-24 h-24 bg-blue-100 rounded-full flex items-center justify-center mx-auto mb-6">
              <Truck className="w-12 h-12 text-blue-400" />
            </div>
            <h3 className="text-2xl font-bold text-gray-900 mb-2">暂无发货规则</h3>
            <p className="text-gray-500 text-lg">添加商品ID和卡券的对应关系。</p>
          </div>
        )}
      </div>

      {showModal && createPortal(
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm flex items-center justify-center z-50 p-4 animate-fade-in">
          <div className="bg-white rounded-[2.5rem] shadow-2xl max-w-2xl w-full max-h-[90vh] overflow-hidden animate-scale-in">
            <div className="bg-gradient-to-r from-blue-400 to-blue-500 p-8">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-4">
                  <div className="w-14 h-14 bg-white/30 rounded-2xl flex items-center justify-center">
                    <Truck className="w-7 h-7 text-white" />
                  </div>
                  <h3 className="text-3xl font-black text-white">{editingRule ? '编辑发货规则' : '添加发货规则'}</h3>
                </div>
                <button onClick={() => setShowModal(false)} className="p-3 bg-white/30 rounded-2xl hover:bg-white/40 transition-colors">
                  <X className="w-6 h-6 text-white" />
                </button>
              </div>
            </div>

            <div className="p-8 space-y-6 overflow-y-auto max-h-[60vh]">
              <div>
                <label className="flex items-center gap-2 text-sm font-black text-gray-900 mb-3">
                  <Truck className="w-5 h-5 text-blue-500" />
                  商品ID
                </label>
                <select
                  value={form.itemId}
                  onChange={(e) => setForm({ ...form, itemId: e.target.value })}
                  className="w-full px-6 py-4 rounded-2xl font-medium border-2 border-gray-200 focus:border-blue-400 focus:ring-4 focus:ring-blue-400/20 transition-all bg-gray-50"
                >
                  <option value="">请选择商品</option>
                  {availableItems.map((item) => (
                    <option key={`${item.cookie_id}-${item.item_id}`} value={item.item_id}>
                      {item.item_title || '未知商品'}（{item.item_id}）
                    </option>
                  ))}
                </select>
                <p className="text-sm text-gray-500 mt-2 ml-1">使用对话和订单里提取到的商品ID做精确匹配。</p>
              </div>

              <div>
                <label className="flex items-center gap-2 text-sm font-black text-gray-900 mb-3">
                  <Sparkles className="w-5 h-5 text-blue-500" />
                  关联卡券
                </label>
                <select
                  value={form.cardId}
                  onChange={(e) => setForm({ ...form, cardId: e.target.value })}
                  className="w-full px-6 py-4 rounded-2xl font-medium border-2 border-gray-200 focus:border-blue-400 focus:ring-4 focus:ring-blue-400/20 transition-all bg-gray-50"
                >
                  <option value="">请选择卡券</option>
                  {cards.map((card) => (
                    <option key={card.id} value={card.id}>
                      {card.name || card.text_content?.substring(0, 30) || `卡券 ${card.id}`}
                      {card.is_multi_spec && ` [${card.spec_name}: ${card.spec_value}]`}
                    </option>
                  ))}
                </select>
                <p className="text-sm text-gray-500 mt-2 ml-1">订单商品ID匹配时发送这组卡券。</p>
              </div>

              <div>
                <label className="block text-sm font-black text-gray-900 mb-3">描述</label>
                <input
                  type="text"
                  value={form.description}
                  onChange={(e) => setForm({ ...form, description: e.target.value })}
                  placeholder="可选，方便识别"
                  className="w-full px-6 py-4 rounded-2xl font-medium border-2 border-gray-200 focus:border-blue-400 focus:ring-4 focus:ring-blue-400/20 transition-all bg-gray-50"
                />
              </div>

              <div className="flex items-center justify-between p-5 bg-blue-50 rounded-2xl border-2 border-blue-200">
                <span className="text-base font-black text-gray-900">启用此规则</span>
                <button
                  type="button"
                  onClick={() => setForm({ ...form, enabled: !form.enabled })}
                  className={`relative inline-flex h-7 w-14 items-center rounded-full transition-all duration-300 ${form.enabled ? 'bg-blue-500' : 'bg-gray-300'}`}
                >
                  <span className={`inline-block h-5 w-5 transform rounded-full bg-white shadow-lg transition-transform duration-300 ${form.enabled ? 'translate-x-8' : 'translate-x-1'}`} />
                </button>
              </div>
            </div>

            <div className="p-8 bg-gray-50 border-t border-gray-100">
              <div className="flex gap-4">
                <button onClick={() => setShowModal(false)} className="flex-1 px-8 py-4 rounded-2xl font-bold bg-white border-2 border-gray-200 hover:bg-gray-50 text-gray-700 transition-all shadow-lg">
                  取消
                </button>
                <button onClick={saveRule} className="flex-1 px-8 py-4 rounded-2xl font-bold bg-blue-500 hover:bg-blue-600 text-white shadow-xl hover:scale-105 transition-all flex items-center justify-center gap-2">
                  <Save className="w-5 h-5" />
                  保存规则
                </button>
              </div>
            </div>
          </div>
        </div>,
        document.body
      )}
    </div>
  );
};

export default Keywords;
