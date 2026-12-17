/**
 * 横向宠物选择 chips：当前选中近黑实底，其余 1px 纸线描边。
 */
import { ScrollView, StyleSheet, Text, Pressable } from 'react-native';

import { clayPress, colors, hairline, radius, space, type } from '@/lib/theme';
import type { Pet } from '@/lib/types';

export function PetPicker({
  pets,
  selectedId,
  onSelect,
  onClear,
  allowNone = false,
}: {
  pets: Pet[];
  selectedId: string | null | undefined;
  onSelect: (petId: string) => void;
  onClear?: () => void;
  allowNone?: boolean;
}) {
  return (
    <ScrollView
      horizontal
      showsHorizontalScrollIndicator={false}
      contentContainerStyle={styles.row}
    >
      {pets.map((pet) => {
        const active = pet.id === selectedId;
        return (
          <Pressable
            key={pet.id}
            onPress={() => onSelect(pet.id)}
            hitSlop={4}
            style={({ pressed }) => [
              styles.chip,
              active ? styles.chipActive : styles.chipIdle,
              pressed && clayPress,
            ]}
          >
            <Text style={active ? styles.chipTextActive : styles.chipTextIdle}>
              {pet.name}
            </Text>
          </Pressable>
        );
      })}
      {allowNone ? (
        <Pressable
          onPress={onClear}
          hitSlop={4}
          accessibilityRole="button"
          accessibilityState={{ selected: selectedId === null }}
          style={({ pressed }) => [
            styles.chip,
            selectedId === null ? styles.chipActive : styles.chipIdle,
            pressed && clayPress,
          ]}
        >
          <Text style={selectedId === null ? styles.chipTextActive : styles.chipTextIdle}>不关联</Text>
        </Pressable>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  row: {
    gap: space.sm,
    paddingVertical: 2,
  },
  chip: {
    borderRadius: radius.pill,
    borderWidth: hairline,
    paddingVertical: space.sm,
    paddingHorizontal: space.lg,
    minHeight: 44,
    alignItems: 'center',
    justifyContent: 'center',
  },
  chipActive: {
    backgroundColor: colors.foreground,
    borderColor: colors.foreground,
  },
  chipIdle: {
    backgroundColor: colors.card,
    borderColor: colors.border,
  },
  chipTextActive: {
    ...type.bodySm,
    color: colors.onPrimary,
    fontWeight: '700',
  },
  chipTextIdle: {
    ...type.bodySm,
    color: colors.body,
    fontWeight: '600',
  },
});
