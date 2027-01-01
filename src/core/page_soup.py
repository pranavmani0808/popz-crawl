"""A BeautifulSoup whose document-wide searches use an index of its tags."""
from bs4 import BeautifulSoup
from bs4.element import Tag

_ATTRIBUTE_NAMES = {'class_': 'class'}


class PageSoup(BeautifulSoup):
    """One page is searched about 90 times (titles, metas, links, ...), and
    each find_all walks the whole document: most of the crawler's CPU time.
    Here the document is walked once, on the first search, and later searches
    look only at tags with the right name or attributes.

    For parsed pages that are read, not edited: tags added or removed after
    the first search are not noticed.
    """
    _all_tags = None  # class attributes, as bs4 turns unknown ones into find()
    _tags_by_name = None

    def find_all(self, name=None, attrs={}, recursive=True, string=None, limit=None, **kwargs):
        names = [name] if isinstance(name, str) else name
        indexable = (recursive and string is None and 'text' not in kwargs and isinstance(attrs, dict)
                     and (names is None or isinstance(names, (list, tuple))
                          and all(isinstance(n, str) and ':' not in n for n in names)))
        wanted = {_ATTRIBUTE_NAMES.get(key, key) for key, value in
                  [*(attrs.items() if isinstance(attrs, dict) else ()), *kwargs.items()]
                  if value is not None and value is not False and key != '_stacklevel'}
        if not indexable or (names is None and not wanted):
            return super().find_all(name, attrs, recursive, string, limit, **kwargs)

        if self._all_tags is None:
            self._build_index()
        if names is None:
            tags = self._all_tags
        elif len(names) == 1:
            tags = self._tags_by_name.get(names[0], ())
        else:  # several names: keep document order
            tags = [tag for tag in self._all_tags if tag.name in names]
        if wanted:
            tags = [tag for tag in tags if wanted <= tag.attrs.keys()]
        kwargs.pop('_stacklevel', None)
        return self._find_all(name, attrs, string, limit, iter(tags), **kwargs)

    def _build_index(self):
        tags, by_name = [], {}
        for node in self.descendants:
            if isinstance(node, Tag):
                tags.append(node)
                by_name.setdefault(node.name, []).append(node)
        self._tags_by_name = by_name
        self._all_tags = tags
