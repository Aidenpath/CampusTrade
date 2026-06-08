// ImageUploader.js —— 多图上传组件（P4 为主，P2 使用）
// 支持 1~9 张，仅 jpg/png，单张 ≤5MB，本地预览，可删除。
// 用法：
//   const up = new ImageUploader(containerEl, { max: 9 });
//   up.render();
//   up.getFiles();   // 返回 File[] 用于 FormData

class ImageUploader {
  constructor(container, options = {}) {
    this.container = container;
    this.max = options.max || 9;
    this.maxSize = 5 * 1024 * 1024;
    this.allowed = ['image/jpeg', 'image/png'];
    this.files = [];   // {file, url}
  }

  render() {
    this.container.innerHTML = `
      <div class="uploader" id="up-list"></div>
      <input type="file" id="up-input" accept=".jpg,.jpeg,.png" multiple style="display:none">
      <div class="up-tip">支持 jpg/png，单张不超过 5MB，1~${this.max} 张</div>`;
    this.listEl = this.container.querySelector('#up-list');
    this.inputEl = this.container.querySelector('#up-input');
    this.inputEl.onchange = (e) => this._add(e.target.files);
    this._draw();
  }

  _add(fileList) {
    for (const f of fileList) {
      if (this.files.length >= this.max) {
        toast(`最多上传 ${this.max} 张`, 'error'); break;
      }
      if (!this.allowed.includes(f.type)) {
        toast(`${f.name} 不是 jpg/png`, 'error'); continue;
      }
      if (f.size > this.maxSize) {
        toast(`${f.name} 超过 5MB`, 'error'); continue;
      }
      this.files.push({ file: f, url: URL.createObjectURL(f) });
    }
    this.inputEl.value = '';
    this._draw();
  }

  _remove(idx) {
    const item = this.files[idx];
    if (item && item.url.startsWith('blob:')) URL.revokeObjectURL(item.url);
    this.files.splice(idx, 1);
    this._draw();
  }

  _draw() {
    this.listEl.innerHTML = '';
    this.files.forEach((it, i) => {
      const div = document.createElement('div');
      div.className = 'up-item';
      div.innerHTML = `<img src="${it.url}"><button class="del" title="删除">✕</button>`;
      div.querySelector('.del').onclick = () => this._remove(i);
      this.listEl.appendChild(div);
    });
    if (this.files.length < this.max) {
      const add = document.createElement('div');
      add.className = 'up-add';
      add.textContent = '+';
      add.onclick = () => this.inputEl.click();
      this.listEl.appendChild(add);
    }
  }

  getFiles() { return this.files.map(it => it.file); }
  count() { return this.files.length; }
}
