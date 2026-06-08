"""
utils/categories.py —— 无限级分类树构建（辅助函数）

把扁平的分类列表（每行含 id, name, parent_id）递归组装成嵌套树。
"""


def build_category_tree(flat_rows, parent_id=None):
    """
    将扁平分类列表构建为无限级嵌套树。

    :param flat_rows: [{"id":1,"name":"电子数码","parent_id":None,"sort_order":0}, ...]
    :param parent_id: 当前递归的父节点 id（根为 None）
    :return: [{"id","name","children":[...]}, ...]
    """
    tree = []
    children = [r for r in flat_rows if r["parent_id"] == parent_id]
    children.sort(key=lambda r: (r.get("sort_order", 0), r["id"]))
    for node in children:
        sub = build_category_tree(flat_rows, node["id"])
        tree.append({
            "id": node["id"],
            "name": node["name"],
            "is_leaf": len(sub) == 0,
            "children": sub,
        })
    return tree


def get_category_path(flat_rows, category_id):
    """
    返回某分类从根到自身的路径名，如 ["电子数码","手机通讯","手机"]。
    用于商品详情展示面包屑。
    """
    by_id = {r["id"]: r for r in flat_rows}
    path = []
    cur = by_id.get(category_id)
    while cur:
        path.append(cur["name"])
        cur = by_id.get(cur["parent_id"]) if cur["parent_id"] else None
    return list(reversed(path))


def is_leaf_category(flat_rows, category_id):
    """判断某分类是否为叶子节点（没有子分类）。"""
    return not any(r["parent_id"] == category_id for r in flat_rows)
