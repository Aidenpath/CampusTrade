// CategoryTree.js —— 无限级分类树组件（P2 + P4）
// 用法：
//   const tree = new CategoryTree(containerEl, { onSelect: (node) => {...} });
//   tree.load();                  // 从 /api/categories 拉取并渲染
//   tree.setSelected(categoryId); // 回显选中（编辑页用）

class CategoryTree {
  constructor(container, options = {}) {
    this.container = container;
    this.onSelect = options.onSelect || function () {};
    this.selectedId = null;
    this.flat = {};   // id -> node
  }

  async load() {
    this.container.innerHTML = '<div style="color:#8a94a6;padding:8px">加载分类中...</div>';
    try {
      const data = await apiGet('/api/categories');
      this.render(data.categories || []);
    } catch (e) {
      this.container.innerHTML = '<div style="color:#e5484d;padding:8px">分类加载失败：' + esc(e.message) + '</div>';
    }
  }

  render(nodes) {
    this.container.innerHTML = '';
    const root = document.createElement('div');
    root.className = 'cat-tree';
    root.appendChild(this._buildNodes(nodes));
    this.container.appendChild(root);

    const tip = document.createElement('div');
    tip.className = 'cat-selected-tip';
    tip.id = 'cat-tip';
    tip.textContent = '尚未选择分类（请选择最末级分类）';
    this.container.appendChild(tip);
  }

  _buildNodes(nodes) {
    const frag = document.createDocumentFragment();
    nodes.forEach(node => {
      this.flat[node.id] = node;
      const wrap = document.createElement('div');
      wrap.className = 'cat-node';

      const label = document.createElement('span');
      label.className = 'cat-label ' + (node.is_leaf ? 'leaf' : 'branch');
      label.dataset.id = node.id;

      if (node.is_leaf) {
        label.textContent = '· ' + node.name;
        label.onclick = () => this._select(node, label);
      } else {
        const toggle = document.createElement('span');
        toggle.className = 'cat-toggle';
        toggle.textContent = '▸';
        const childBox = document.createElement('div');
        childBox.className = 'cat-children';
        childBox.style.display = 'none';
        childBox.appendChild(this._buildNodes(node.children));

        toggle.onclick = () => {
          const open = childBox.style.display !== 'none';
          childBox.style.display = open ? 'none' : 'block';
          toggle.textContent = open ? '▸' : '▾';
        };
        label.textContent = node.name;
        label.onclick = toggle.onclick;

        wrap.appendChild(toggle);
        wrap.appendChild(label);
        wrap.appendChild(childBox);
        frag.appendChild(wrap);
        return;
      }
      wrap.appendChild(label);
      frag.appendChild(wrap);
    });
    return frag;
  }

  _select(node, label) {
    this.container.querySelectorAll('.cat-label.selected')
      .forEach(el => el.classList.remove('selected'));
    label.classList.add('selected');
    this.selectedId = node.id;
    const tip = document.getElementById('cat-tip');
    if (tip) tip.textContent = '已选择：' + node.name;
    this.onSelect(node);
  }

  getSelected() { return this.selectedId; }

  // 编辑页回显：展开并高亮某分类
  setSelected(categoryId) {
    const label = this.container.querySelector(`.cat-label[data-id="${categoryId}"]`);
    if (!label) return;
    // 展开所有祖先 cat-children
    let p = label.parentElement;
    while (p && p !== this.container) {
      if (p.classList && p.classList.contains('cat-children')) {
        p.style.display = 'block';
        const tog = p.previousElementSibling
          ? p.parentElement.querySelector('.cat-toggle') : null;
      }
      p = p.parentElement;
    }
    label.classList.add('selected');
    this.selectedId = categoryId;
    const tip = document.getElementById('cat-tip');
    if (tip) tip.textContent = '已选择：' + label.textContent.replace('· ', '');
  }
}
