import 'package:flutter/material.dart';

import '../../core/theme/kolovibe_theme.dart';

class OrganizationField extends StatelessWidget {
  const OrganizationField({
    super.key,
    required this.label,
    required this.value,
  });

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) => Semantics(
    container: true,
    label: '$label: $value',
    excludeSemantics: true,
    child: Padding(
      padding: const EdgeInsets.only(bottom: 18),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            label,
            style: KoloVibeText.body(
              15,
              weight: FontWeight.w700,
              color: KoloVibeColors.navy,
            ),
          ),
          const SizedBox(height: 4),
          Text(value, style: KoloVibeText.body(14, height: 1.4)),
        ],
      ),
    ),
  );
}
