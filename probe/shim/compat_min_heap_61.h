/* SPDX-License-Identifier: GPL-2.0 */
/*
 * 6.1 版 include/linux/min_heap.h 的等价实现，供 7.3 上编译厂商代码用。
 *
 * 为什么需要它：7.3 重写了 min_heap API ——
 *   - 只有 struct min_heap_char + DEFINE_MIN_HEAP(name, type) 宏
 *   - min_heap_push() 宏要 4 个参数 (_heap, _element, _func, _args)
 *   - struct min_heap_callbacks 里没有 elem_size 字段
 * 而厂商 apusys 的 mdw_cmd.c 用的是 6.1 的写法：
 *   min_heap_push(&heap, &elem, &funcs)      // 3 个参数
 *   min_heap_pop(&heap, &funcs)
 *   结构体初始化里带 .elem_size
 * 所以这里按 6.1 的接口重写一份，vforce.h 里优先包含它。
 */

#ifndef __COMPAT_MIN_HEAP_61_H
#define __COMPAT_MIN_HEAP_61_H

#include <linux/types.h>
#include <linux/string.h>

struct min_heap {
	void *data;
	unsigned int nr;
	unsigned int size;
};

struct min_heap_callbacks {
	int elem_size;
	bool (*less)(const void *lhs, const void *rhs, void *args);
	void (*swp)(void *lhs, void *rhs, void *args);
};

static inline void min_heap_init_inline(struct min_heap *heap, void *data,
					unsigned int size)
{
	heap->data = data;
	heap->nr = 0;
	heap->size = size;
}

static inline void *min_heap_peek_inline(struct min_heap *heap)
{
	return heap->nr ? heap->data : NULL;
}

static inline bool min_heap_full_inline(const struct min_heap *heap)
{
	return heap->nr >= heap->size;
}

static inline void min_heap_swp_inline(const struct min_heap_callbacks *func,
				      void *lhs, void *rhs, void *args)
{
	unsigned char *a = lhs, *b = rhs, tmp;
	int n = func->elem_size;

	if (func->swp) {
		func->swp(lhs, rhs, args);
		return;
	}
	while (n-- > 0) {
		tmp = a[n];
		a[n] = b[n];
		b[n] = tmp;
	}
}

static inline void min_heap_sift_up(struct min_heap *heap,
				    const struct min_heap_callbacks *func,
				    unsigned int pos, void *args)
{
	unsigned char *data = heap->data;
	int es = func->elem_size;

	while (pos) {
		unsigned int parent = (pos - 1) / 2;

		if (!func->less(data + pos * es, data + parent * es, args))
			break;
		min_heap_swp_inline(func, data + pos * es, data + parent * es, args);
		pos = parent;
	}
}

static inline void min_heap_sift_down(struct min_heap *heap,
				      const struct min_heap_callbacks *func,
				      unsigned int pos, void *args)
{
	unsigned char *data = heap->data;
	unsigned int n = heap->nr;
	int es = func->elem_size;

	for (;;) {
		unsigned int left = 2 * pos + 1;
		unsigned int right = left + 1;
		unsigned int smallest = pos;

		if (left < n &&
		    func->less(data + left * es, data + smallest * es, args))
			smallest = left;
		if (right < n &&
		    func->less(data + right * es, data + smallest * es, args))
			smallest = right;
		if (smallest == pos)
			break;
		min_heap_swp_inline(func, data + pos * es, data + smallest * es, args);
		pos = smallest;
	}
}

static inline bool min_heap_push_inline(struct min_heap *heap,
					const void *element,
					const struct min_heap_callbacks *func,
					void *args)
{
	if (min_heap_full_inline(heap))
		return false;
	memcpy((unsigned char *)heap->data + heap->nr * func->elem_size,
	       element, func->elem_size);
	heap->nr++;
	min_heap_sift_up(heap, func, heap->nr - 1, args);
	return true;
}

static inline void min_heap_pop_inline(struct min_heap *heap,
				       const struct min_heap_callbacks *func,
				       void *args)
{
	if (!heap->nr)
		return;
	heap->nr--;
	if (heap->nr)
		memcpy(heap->data,
		       (unsigned char *)heap->data + heap->nr * func->elem_size,
		       func->elem_size);
	min_heap_sift_down(heap, func, 0, args);
}

static inline void min_heap_pop_push_inline(struct min_heap *heap,
					    const void *element,
					    const struct min_heap_callbacks *func,
					    void *args)
{
	memcpy(heap->data, element, func->elem_size);
	min_heap_sift_down(heap, func, 0, args);
}

/* 6.1 的函数名直接当宏暴露（7.3 那份头里的同名宏不会进厂商 TU） */
#define min_heap_init(_heap, _data, _size) \
	min_heap_init_inline((_heap), (_data), (_size))
#define min_heap_peek(_heap)		min_heap_peek_inline((_heap))
#define min_heap_full(_heap)		min_heap_full_inline((_heap))
#define min_heap_push(_heap, _element, _func) \
	min_heap_push_inline((_heap), (_element), (_func), NULL)
#define min_heap_pop(_heap, _func)	min_heap_pop_inline((_heap), (_func), NULL)
#define min_heap_pop_push(_heap, _element, _func) \
	min_heap_pop_push_inline((_heap), (_element), (_func), NULL)

#endif /* __COMPAT_MIN_HEAP_61_H */
