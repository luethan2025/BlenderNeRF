import bpy


# blender nerf shared ui properties class
class BlenderNeRF_UI(bpy.types.Panel):
    '''BlenderNeRF UI'''
    bl_idname = 'VIEW3D_PT_blender_nerf_ui'
    bl_label = 'BlenderNeRF shared UI'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'BlenderNeRF'

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        layout.alignment = 'CENTER'

        row = layout.row(align=True)
        row.prop(scene, 'train_data', toggle=True)
        row.prop(scene, 'val_data', toggle=True)
        row.prop(scene, 'test_data', toggle=True)

        if scene.render_stage:
            box = layout.box()
            box.label(text=scene.render_stage)
            if scene.render_stage == 'Encoding animation.mp4':
                progress = box.row()
                progress.enabled = False
                progress.prop(scene, 'render_progress', text='Encoding', slider=True)

            elapsed = int(scene.render_elapsed)
            box.label(text=f"Stage time: {elapsed // 3600:02d}:{(elapsed % 3600) // 60:02d}:{elapsed % 60:02d}")
            if scene.render_status:
                box.label(text=scene.render_status, icon='ERROR')

        if not (scene.train_data or scene.val_data or scene.test_data):
            layout.label(text='Nothing will happen!')

        else:
            layout.prop(scene, 'aabb')

            layout.prop(scene, 'use_transparent_background', text='Use Transparent Background')
            layout.prop(scene, 'splats', text='Gaussian Points (PLY file)')
            layout.prop(scene, 'logs')

            if scene.splats:
                layout.separator()
                layout.label(text='Gaussian Test Camera Poses')
                row = layout.row(align=True)
                row.prop(scene, 'splats_test_dummy', toggle=True, text='Dummy')
                row.prop(scene, 'splats_test_dummy', toggle=True, text='Full', invert_checkbox=True)

            layout.separator()
            layout.label(text='File Format')

            row = layout.row(align=True)
            row.prop(scene, 'nerf', toggle=True, text='NGP', invert_checkbox=True)
            row.prop(scene, 'nerf', toggle=True)

            layout.separator()
            layout.use_property_split = True
            layout.prop(scene, 'save_path')